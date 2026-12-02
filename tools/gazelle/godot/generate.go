// Sections: Generation, Targets.

package godot

import (
	"log"
	"maps"
	"path"
	"slices"

	"github.com/bazelbuild/bazel-gazelle/language"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

// ==== Generation ==============================================================

// What Resolve receives for a godot_resources target: the references of its files, the
// res:// paths their other literals name, and the unit, with the attributes that Resolve sets
// which the existing target keeps. Gazelle resolves the generated target before it merges it
// into the existing one, so only generation sees a `# keep`.
type unitImports struct {
	*unit
	refs     []reference
	literals []string
}

// generates reports whether the language declares anything in the directory.
func (gc *godotConfig) generates() bool {
	return gc.enabled && gc.project != nil && !gc.ignored
}

func (l *godotLang) GenerateRules(args language.GenerateArgs) language.GenerateResult {
	gc := getConfig(args.Config)
	if !gc.generates() {
		return language.GenerateResult{}
	}
	files := l.directoryFiles(args)
	if !gc.isPackage(args) {
		// The nearest package above declares the directory's files.
		l.pending[args.Rel] = files
		return language.GenerateResult{}
	}
	p := l.newPackageFiles(args, gc.project, files)
	return l.generatePackage(p, gc)
}

func (l *godotLang) generatePackage(p *packageFiles, gc *godotConfig) language.GenerateResult {
	var result language.GenerateResult
	if p.prefix == "" {
		existing := p.existingProject()
		r := p.projectRule(gc, existing)
		add(&result, r, l.projectImports(p, r, existing))
	}
	units := p.units(gc)
	if units == nil {
		return result
	}
	suites := p.addResources(&result, units, gc)
	if gc.tests && !gc.replacement {
		if name, ok := p.testName(suites); ok {
			add(&result, p.testRule(name, suites), nil)
		}
	}
	return result
}

// isPackage reports whether a directory is a package: one with a BUILD file, or a project's.
func (gc *godotConfig) isPackage(args language.GenerateArgs) bool {
	return args.File != nil || gc.project.rel == args.Rel
}

func add(result *language.GenerateResult, r *rule.Rule, imports interface{}) {
	result.Gen = append(result.Gen, r)
	result.Imports = append(result.Imports, imports)
}

// addResources declares the units in the order of their names, an empty one as empty, and
// returns the labels of those that hold suites.
func (p *packageFiles) addResources(result *language.GenerateResult, units map[string]*unit, gc *godotConfig) []string {
	var suites []string
	for _, name := range slices.Sorted(maps.Keys(units)) {
		u := units[name]
		if len(u.files) == 0 && len(u.other) == 0 {
			result.Empty = append(result.Empty, rule.NewRule(u.kind.ruleKind(gc), name))
			continue
		}
		r, imports := p.resourcesRule(name, u, gc)
		add(result, r, imports)
		if slices.ContainsFunc(u.files, p.isSuite) {
			suites = append(suites, ":"+name)
		}
	}
	return suites
}

// ==== Targets =================================================================

func (p *packageFiles) projectRule(gc *godotConfig, existing *rule.Rule) *rule.Rule {
	r := rule.NewRule(projectKind, p.project.label.Name)
	r.SetAttr(gc.projectConfigAttr(), projectFile)
	if p.args.File == nil || gc.replacement {
		if existing == nil {
			r.SetAttr("visibility", p.projectVisibility())
		}
	}
	return r
}

func (l *godotLang) projectImports(p *packageFiles, r, existing *rule.Rule) interface{} {
	if !getConfig(p.args.Config).replacement {
		preserveDeps(r, existing)
		return nil
	}
	u := &unit{}
	if existing != nil {
		if existing.ShouldKeep() {
			return nil
		}
		p.existingDeps(u, existing)
		if u.kept["deps"] {
			preserveDeps(r, existing)
			return nil
		}
	}
	scan := l.scanFiles(p.args.Config, []string{path.Join(p.args.Rel, projectFile)}, []string{"res://" + projectFile})[0]
	return unitImports{unit: u, refs: scan.Refs}
}

func (p *packageFiles) existingProject() *rule.Rule {
	if p.args.File != nil {
		for _, r := range p.args.File.Rules {
			if r.Name() == p.project.label.Name && isKind(p.args.Config, r, projectKind) {
				return r
			}
		}
	}
	return nil
}

func preserveDeps(generated, existing *rule.Rule) {
	if existing != nil && existing.Attr("deps") != nil {
		generated.SetAttr("deps", existing.Attr("deps"))
	}
}

func (p *packageFiles) projectVisibility() []string {
	return []string{"//" + p.project.rel + ":__subpackages__"}
}

// resourcesRule declares a unit and gathers the references of its files.
func (p *packageFiles) resourcesRule(name string, u *unit, gc *godotConfig) (*rule.Rule, unitImports) {
	r := rule.NewRule(u.kind.ruleKind(gc), name)
	r.SetAttr("srcs", p.unitSources(u))
	if p.prefix != "" {
		r.SetAttr("prefix", p.prefix)
	}
	if u.kind == importUnit {
		p.importAttributes(r, u, gc)
	}
	if gc.replacement {
		p.replacementAttributes(r, u)
	}
	return r, p.resourceImports(u)
}

func (p *packageFiles) unitSources(u *unit) []string {
	srcs := slices.Clone(u.other)
	srcs = append(srcs, u.files...)
	if u.kind != importUnit {
		for _, file := range u.files {
			srcs = append(srcs, p.sidecars(file)...)
		}
	}
	return sortedUnique(srcs)
}

func (p *packageFiles) resourceImports(u *unit) unitImports {
	imports := unitImports{unit: u}
	for _, file := range u.files {
		imports.refs = append(imports.refs, p.scans[file].Refs...)
		imports.literals = append(imports.literals, p.scans[file].Runtime...)
	}
	imports.refs = sortedReferences(imports.refs)
	imports.literals = sortedUnique(imports.literals)
	return imports
}

func (p *packageFiles) replacementAttributes(r *rule.Rule, u *unit) {
	if u.existing == nil {
		r.SetAttr("visibility", p.projectVisibility())
	}
	if u.kept["deps"] {
		preserveDeps(r, u.existing)
	}
}

func (p *packageFiles) importAttributes(r *rule.Rule, u *unit, gc *godotConfig) {
	inputs := slices.Clone(u.inputs)
	for _, file := range u.files {
		inputs = append(inputs, p.sidecars(file)...)
	}
	if len(inputs) > 0 {
		r.SetAttr("inputs", sortedUnique(inputs))
	}
	if u.existing == nil {
		if gc.importEditor == "" {
			log.Fatalf("%s: set # gazelle:%s <editor label> to import %s", p.args.Rel, importEditorDirective, r.Name())
		}
		r.SetAttr("editor", gc.importEditor)
	}
}
