// Sections: Index, Resolution.

package godot

import (
	"log"
	"maps"
	"path"
	"reflect"
	"slices"
	"strings"

	"github.com/bazelbuild/bazel-gazelle/config"
	"github.com/bazelbuild/bazel-gazelle/label"
	"github.com/bazelbuild/bazel-gazelle/pathtools"
	"github.com/bazelbuild/bazel-gazelle/repo"
	"github.com/bazelbuild/bazel-gazelle/resolve"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

// ==== Index ===================================================================

// The index holds what targets provide: the res:// paths of their files, the UIDs those
// declare and the global classes their scripts declare. A res:// path and a class name hold
// within one project, so a target inside a project provides them as `<value>@<project
// directory>`, one outside every project, such as an add-on's, provides them plain. UIDs are
// unique across projects.
func qualified(value string, p *project) string {
	if p == nil {
		return value
	}
	return value + "@" + p.rel
}

func importSpec(value string) resolve.ImportSpec {
	return resolve.ImportSpec{Lang: languageName, Imp: value}
}

// An importer gathers what one target provides.
type importer struct {
	lang    *godotLang
	c       *config.Config
	project *project
	pkg     string
	specs   []resolve.ImportSpec
}

// add records a value the target provides; one that holds within a project is qualified.
func (im *importer) add(value string, inProject bool) {
	if inProject {
		value = qualified(value, im.project)
	}
	im.specs = append(im.specs, importSpec(value))
}

// Imports indexes content and import targets by their files, add-ons and extensions by the
// resource paths Godot loads them from, an add-on's directory, as `res://<directory>/` (by
// default `addons/<name>`), and an extension's .gdextension file (by default
// `addons/<name>/<name>.gdextension`), and extensions by the classes their C++ sources in
// the package register: those of the targets its library reaches in the package.
func (l *godotLang) Imports(c *config.Config, r *rule.Rule, f *rule.File) []resolve.ImportSpec {
	gc := getConfig(c)
	im := &importer{lang: l, c: c, project: gc.project, pkg: f.Pkg}
	switch {
	case isKind(c, r, contentKind):
		im.resources(r, sourceFiles(r))
	case isKind(c, r, importKind):
		im.resources(r, importSources(r))
	case isKind(c, r, addonKind):
		im.addon(r)
	case isKind(c, r, extensionKind):
		im.extension(r, f)
	}
	return im.specs
}

// Only the import roots and their sidecars provide resource identities. Other
// inputs may be build-time companions that Godot never packs as resources.
func importSources(r *rule.Rule) []string {
	srcs := sourceFiles(r)
	inputs := r.AttrStrings("inputs")
	for _, input := range inputs {
		if slices.Contains(srcs, sidecarSource(input)) {
			srcs = append(srcs, input)
		}
	}
	return srcs
}

func (im *importer) resources(r *rule.Rule, srcs []string) {
	prefix, strip := r.AttrString("prefix"), r.AttrString("strip_prefix")
	resPaths := make([]string, len(srcs))
	for i, src := range srcs {
		resPaths[i] = "res://" + path.Join(prefix, pathtools.TrimPrefix(src, strip))
	}
	for i, s := range im.scan(srcs, resPaths) {
		im.resourceFile(srcs[i], resPaths[i], s)
	}
}

// scan returns what the scanner finds in files of the target's package.
func (im *importer) scan(srcs, resPaths []string) []scanned {
	rels := make([]string, len(srcs))
	for i, src := range srcs {
		rels[i] = path.Join(im.pkg, src)
	}
	return im.lang.scanFiles(im.c, rels, resPaths)
}

// resourceFile records what a file of a content or import target provides: the UID it or its
// sidecar declares, and a file's res:// path and global classes.
func (im *importer) resourceFile(src, resPath string, s scanned) {
	for _, uid := range s.UIDs {
		im.add(uid, false)
	}
	if sidecarSource(src) != "" {
		return
	}
	im.add(resPath, true)
	for _, class := range s.Classes {
		im.add(class, true)
	}
}

func (im *importer) addon(r *rule.Rule) {
	directory := r.AttrString("directory")
	if directory == "" {
		directory = "addons/" + r.Name()
	}
	im.add("res://"+strings.Trim(directory, "/")+"/", true)
}

func (im *importer) extension(r *rule.Rule, f *rule.File) {
	resourcePath := r.AttrString("resource_path")
	if resourcePath == "" {
		resourcePath = "addons/" + r.Name() + "/" + r.Name() + ".gdextension"
	}
	im.add("res://"+resourcePath, true)
	srcs := reachedSources(r, f)
	resPaths := make([]string, len(srcs))
	for i, src := range srcs {
		resPaths[i] = "res://" + src
	}
	for _, s := range im.scan(srcs, resPaths) {
		for _, class := range s.Classes {
			im.add(class, true)
		}
	}
}

// reachedSources returns the files of the package in the srcs of the targets an extension's
// library reaches through library and deps within the package, in every branch of a
// select(): its godot_extension_library and the cc_library of its code.
func reachedSources(extension *rule.Rule, f *rule.File) []string {
	rules := map[string]*rule.Rule{}
	for _, r := range f.Rules {
		rules[r.Name()] = r
	}
	var srcs []string
	seen := map[string]bool{}
	pending := []*rule.Rule{extension}
	for len(pending) > 0 {
		r := pending[0]
		pending = pending[1:]
		srcs = append(srcs, sourceFiles(r)...)
		for _, attr := range []string{"library", "deps"} {
			for _, name := range localTargets(r.Attr(attr)) {
				if next, ok := rules[name]; ok && !seen[name] {
					seen[name] = true
					pending = append(pending, next)
				}
			}
		}
	}
	slices.Sort(srcs)
	return slices.Compact(srcs)
}

// localTargets returns the names of the package's targets that an attribute's value names
// as ":name", in every branch of a select().
func localTargets(value any) []string {
	var names []string
	for _, text := range stringLiterals(reflect.ValueOf(value)) {
		if name, ok := strings.CutPrefix(text, ":"); ok {
			names = append(names, name)
		}
	}
	return names
}

// stringLiterals returns the values of the string literals in an expression. Gazelle hands
// attribute values over as buildtools expressions, whose package this module does not
// depend on, so the walk finds the literals by their type's name.
func stringLiterals(v reflect.Value) []string {
	switch v.Kind() {
	case reflect.Pointer, reflect.Interface:
		if v.IsNil() {
			return nil
		}
		return stringLiterals(v.Elem())
	case reflect.Slice:
		var values []string
		for i := range v.Len() {
			values = append(values, stringLiterals(v.Index(i))...)
		}
		return values
	case reflect.Struct:
		return structLiterals(v)
	}
	return nil
}

// structLiterals returns a StringExpr's value, the literals of a dict entry's value, or
// the string literals of a node's exported fields.
func structLiterals(v reflect.Value) []string {
	switch v.Type().Name() {
	case "StringExpr":
		return []string{v.FieldByName("Value").String()}
	case "KeyValueExpr":
		// A select()'s key is a condition, not a dependency.
		return stringLiterals(v.FieldByName("Value"))
	}
	var values []string
	for i := range v.NumField() {
		if v.Type().Field(i).IsExported() {
			values = append(values, stringLiterals(v.Field(i))...)
		}
	}
	return values
}

// sourceFiles returns the entries of a target's srcs that name files of its package.
func sourceFiles(r *rule.Rule) []string {
	return slices.DeleteFunc(r.AttrStrings("srcs"), isLabel)
}

func isLabel(src string) bool {
	return strings.HasPrefix(src, ":") || strings.HasPrefix(src, "@") || strings.Contains(src, "//")
}

// ==== Resolution ==============================================================

// A resolver finds the targets that provide the references of one target.
type resolver struct {
	c          *config.Config
	ix         *resolve.RuleIndex
	project    *project
	from       label.Label
	formatDeps map[string][]label.Label
	// The deps the existing target chose.
	chosen []label.Label
}

// Resolve sets deps from static references and literal FileAccess paths.
//
// Gazelle's resolve.Resolver interface defines the parameters.
// @codescene(disable:"Excess Number of Function Arguments")
func (l *godotLang) Resolve(c *config.Config, ix *resolve.RuleIndex, _ *repo.RemoteCache, r *rule.Rule, imports interface{}, from label.Label) {
	ui, ok := imports.(unitImports)
	if !ok || ui.keptDeps {
		return
	}
	gc := getConfig(c)
	rv := resolver{c: c, ix: ix, project: gc.project, from: from, formatDeps: gc.formatDeps, chosen: ui.deps}
	deps := rv.deps(ui)
	maps.Copy(deps, rv.runtimeDeps(ui, deps))
	setLabels(r, "deps", deps)
}

// deps returns the targets that provide what the unit's files reference at load time, with
// those their formats need.
func (rv resolver) deps(ui unitImports) map[string]bool {
	deps := rv.all(ui.refs, nil)
	for _, file := range ui.files {
		for _, dep := range rv.formatDeps[format(file)] {
			deps[rv.relative(dep)] = true
		}
	}
	return deps
}

// runtimeDeps returns the targets that provide the res:// paths the unit's literals name,
// but not those of its deps.
func (rv resolver) runtimeDeps(ui unitImports, deps map[string]bool) map[string]bool {
	runtime := make([]reference, 0, len(ui.literals))
	for _, literal := range ui.literals {
		runtime = append(runtime, reference{Kind: kindRes, Value: literal})
	}
	return rv.all(runtime, deps)
}

// all returns the labels, relative to the target, of the targets that provide the
// references, leaving out those in skip.
func (rv resolver) all(refs []reference, skip map[string]bool) map[string]bool {
	found := map[string]bool{}
	for _, ref := range refs {
		for _, dep := range rv.lookup(ref) {
			if rel := rv.relative(dep); !skip[rel] {
				found[rel] = true
			}
		}
	}
	return found
}

func (rv resolver) relative(dep label.Label) string {
	return dep.Rel(rv.from.Repo, rv.from.Pkg).String()
}

func setLabels(r *rule.Rule, key string, labels map[string]bool) {
	if len(labels) == 0 {
		r.DelAttr(key)
		return
	}
	r.SetAttr(key, slices.Sorted(maps.Keys(labels)))
}

// lookup finds the targets that provide a reference: the one a resolve directive names, else
// the one the index holds, in the referencing project before outside every project, else
// for a res:// path no target provides, the targets its format needs. A res:// path is also
// provided by the add-on whose directory holds it. A reference no target provides, such as
// one to a built-in class, resolves to nothing; one to the referencing target itself too.
func (rv resolver) lookup(ref reference) []label.Label {
	if dep, ok := rv.override(ref); ok {
		if dep == label.NoLabel || dep.Equal(rv.from) {
			return nil
		}
		return []label.Label{dep}
	}
	if results := rv.indexed(ref); len(results) > 0 {
		return rv.choose(ref, results)
	}
	if ref.Kind != kindRes {
		return nil
	}
	return rv.formatDeps[format(ref.Value)]
}

// indexed returns the targets the index holds for the first of a reference's keys it knows.
func (rv resolver) indexed(ref reference) []resolve.FindResult {
	for _, value := range candidates(ref) {
		for _, key := range []string{qualified(value, rv.project), value} {
			if results := rv.ix.FindRulesByImportWithConfig(rv.c, importSpec(key), languageName); len(results) > 0 {
				return results
			}
		}
	}
	return nil
}

// override returns the target a resolve directive names for the reference: one for its
// kind, such as `class`, or one for the language.
func (rv resolver) override(ref reference) (label.Label, bool) {
	for _, lang := range []string{string(ref.Kind), languageName} {
		if dep, ok := resolve.FindRuleWithOverride(rv.c, importSpec(ref.Value), lang); ok {
			return dep, true
		}
	}
	return label.NoLabel, false
}

// choose picks the target among those the index holds for a reference: none when the
// referencing target is among them, which another target may share a file with. When
// several provide it, those the existing target already names stay; with none or several
// of them, a message asks for the one it uses.
func (rv resolver) choose(ref reference, results []resolve.FindResult) []label.Label {
	if slices.ContainsFunc(results, func(r resolve.FindResult) bool { return r.IsSelfImport(rv.from) }) {
		return nil
	}
	if len(results) == 1 {
		return []label.Label{results[0].Label}
	}
	var chosen []label.Label
	for _, r := range results {
		if slices.ContainsFunc(rv.chosen, r.Label.Equal) {
			chosen = append(chosen, r.Label)
		}
	}
	switch len(chosen) {
	case 0:
		log.Printf("%s: %s %s is provided by several targets, %s and %s; add the one it uses to its deps", rv.from, ref.Kind, ref.Value, results[0].Label, results[1].Label)
	case 1:
	default:
		log.Printf("%s: %s %s is provided by several targets that its deps name, %s and %s; keep the one it uses", rv.from, ref.Kind, ref.Value, chosen[0], chosen[1])
	}
	return chosen
}

// candidates returns the index keys that may provide a reference, the most specific first: a
// res:// path itself, then each directory above it.
func candidates(ref reference) []string {
	values := []string{ref.Value}
	if ref.Kind != kindRes {
		return values
	}
	for dir := path.Dir(strings.TrimPrefix(ref.Value, "res://")); dir != "."; dir = path.Dir(dir) {
		values = append(values, "res://"+dir+"/")
	}
	return values
}

// absolute returns the labels among values, absolute and with the repository spelled as the
// index spells it, so that `:ext`, `//pkg:ext` and `@repo//pkg:ext` of the main repository
// compare equal.
func (p *packageFiles) absolute(values []string) []label.Label {
	var labels []label.Label
	for _, value := range values {
		if l, err := label.Parse(value); err == nil {
			labels = append(labels, inRepository(l, p.args.Config.RepoName, p.args.Rel))
		}
	}
	return labels
}

// inRepository returns a label absolute in the repository named repo, with that name spelled.
func inRepository(l label.Label, repo, rel string) label.Label {
	l = l.Abs(repo, rel)
	if l.Repo == "" {
		l.Repo = repo
	}
	return l
}
