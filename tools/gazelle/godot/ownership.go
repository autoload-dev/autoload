package godot

import (
	"log"
	"reflect"
	"slices"

	"github.com/bazelbuild/bazel-gazelle/rule"
)

// claimExisting gives each existing godot_resources target the files it lists, claims the
// files other targets list in any attribute, and reserves the names of the targets it leaves
// alone: those of other kinds, kept ones and those without files to list. It reports false
// for srcs that are no literal list.
func (g *grouping) claimExisting() bool {
	if g.p.args.File == nil {
		return true
	}
	for _, r := range g.p.args.File.Rules {
		kind := g.managedKind(r)
		switch {
		case kind == unmanagedUnit:
			g.reserve(r)
		case opaqueSources(r, kind):
			if !g.gc.replacement {
				log.Printf("%s: a godot_resources target's srcs are no list of files; leaving the package's resources as they are", g.p.args.Rel)
			}
			return false
		case g.isManual(r):
			g.reserve(r)
		default:
			g.addExisting(r, kind)
		}
	}
	return true
}

func opaqueSources(r *rule.Rule, kind unitKind) bool {
	if opaqueAttr(r, "srcs") {
		return true
	}
	return kind == importUnit && opaqueAttr(r, "inputs")
}

func (g *grouping) isManual(r *rule.Rule) bool {
	if r.ShouldKeep() || len(r.AttrStrings("srcs")) == 0 {
		return true
	}
	return g.manualMapping(r)
}

func (g *grouping) reserve(r *rule.Rule) {
	g.claimAll(r)
	g.reserved[r.Name()] = true
}

func (g *grouping) addExisting(r *rule.Rule, kind unitKind) {
	u := g.existingUnit(r.AttrStrings("srcs"))
	u.kind, u.existing = kind, r
	g.p.existingDeps(u, r)
	if kind == importUnit {
		u.inputs = g.importInputs(r.AttrStrings("inputs"))
	}
	g.units[r.Name()] = u
}

func (g *grouping) manualMapping(r *rule.Rule) bool {
	if !g.gc.replacement {
		return false
	}
	return r.Attr("remap") != nil || r.Attr("strip_prefix") != nil ||
		r.Attr("prefix") != nil && r.AttrString("prefix") != g.p.prefix
}

func opaqueAttr(r *rule.Rule, key string) bool {
	value := r.Attr(key)
	if value == nil {
		return false
	}
	strings := r.AttrStrings(key)
	if strings == nil {
		return true
	}
	// AttrStrings found a list. A shorter result means it skipped computed entries.
	return reflect.ValueOf(value).Elem().FieldByName("List").Len() != len(strings)
}

func (g *grouping) managedKind(r *rule.Rule) unitKind {
	if isKind(g.p.args.Config, r, g.gc.contentKind()) {
		return contentUnit
	}
	if g.gc.replacement && isKind(g.p.args.Config, r, importKind) {
		return importUnit
	}
	return unmanagedUnit
}

func (p *packageFiles) existingDeps(u *unit, r *rule.Rule) {
	u.kept = keptResolveAttrs(r)
	if getConfig(p.args.Config).replacement && opaqueAttr(r, "deps") {
		u.kept["deps"] = true
	}
	u.deps = p.absolute(r.AttrStrings("deps"))
	u.runtimeDeps = p.absolute(r.AttrStrings("runtime_deps"))
}

func (g *grouping) importInputs(inputs []string) []string {
	var kept []string
	for _, src := range inputs {
		if isLabel(src) || g.p.hasOrGenerates(src) {
			kept = append(kept, src)
			g.claim(src)
		}
	}
	return kept
}

// claimAll claims the strings of every list attribute of a target of another kind, such as
// an add-on's srcs and editor_srcs.
func (g *grouping) claimAll(r *rule.Rule) {
	for _, key := range r.AttrKeys() {
		g.claim(r.AttrStrings(key)...)
	}
}

func (g *grouping) claim(files ...string) {
	for _, file := range files {
		g.claimed[file] = true
	}
}

// existingUnit keeps the entries of an existing target's srcs that still name something:
// files of the package, whose sidecars follow them, labels and generated files.
func (g *grouping) existingUnit(srcs []string) *unit {
	u := &unit{}
	for _, src := range srcs {
		switch {
		case g.p.isSidecar(src):
		case g.p.has(src):
			u.files = append(u.files, src)
			g.claim(src)
		case isLabel(src) || slices.Contains(g.p.args.GenFiles, src):
			u.other = append(u.other, src)
		}
	}
	return u
}
