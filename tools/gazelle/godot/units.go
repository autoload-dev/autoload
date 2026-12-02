// Sections: Grouping, Unit names.

package godot

import (
	"path"
	"slices"

	"github.com/bazelbuild/bazel-gazelle/label"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

// ==== Grouping ================================================================

// The generated target depends on whether its files need a separate import action.
type unitKind int

const (
	unmanagedUnit unitKind = iota
	contentUnit
	importUnit
)

func (kind unitKind) ruleKind(gc *godotConfig) string {
	if kind == importUnit {
		return importKind
	}
	return gc.contentKind()
}

// A target's sources, generated inputs and dependency choices.
type unit struct {
	kind                 unitKind
	existing             *rule.Rule
	files, other, inputs []string
	// Which attributes that Resolve sets the existing target keeps, and its deps, among
	// which the choice of a person stays when several targets provide a reference.
	kept              map[string]bool
	deps, runtimeDeps []label.Label
}

// chosen returns the providers the existing target names in deps and runtime_deps.
func (u *unit) chosen() []label.Label {
	return append(slices.Clone(u.deps), u.runtimeDeps...)
}

// A grouping assigns the package's resources to import units by their names. The names of
// the package's other targets, its project's and its test's are reserved: no unit takes them.
type grouping struct {
	gc       *godotConfig
	p        *packageFiles
	units    map[string]*unit
	claimed  map[string]bool
	reserved map[string]bool
}

// units groups the package's resources into import units by their names. An existing
// godot_resources target keeps the files its srcs list; the others form a unit per imported
// asset, named after it, with a glTF's buffers and images in the glTF's, one of the GdUnit
// suites, `suites`, and one per directory of the remaining resources, named after it. A file
// that a target of another kind lists, such as a godot_addon, belongs to no unit. It returns
// nil when an existing target's srcs are no literal list, whose files it cannot know.
func (p *packageFiles) units(gc *godotConfig) map[string]*unit {
	g := &grouping{gc: gc, p: p, units: map[string]*unit{}, claimed: map[string]bool{}, reserved: map[string]bool{}}
	if !g.claimExisting() {
		return nil
	}
	if p.prefix == "" {
		g.reserved[p.project.label.Name] = true
	}
	members := p.members()
	g.addGLTFs(members)
	g.addRest(members)
	return g.units
}

func (g *grouping) unit(name string) *unit {
	if g.reserved[name] {
		name += "_resources"
	}
	u, ok := g.units[name]
	if !ok {
		u = &unit{kind: contentUnit}
		g.units[name] = u
	}
	return u
}

func (g *grouping) addFile(u *unit, file string) {
	u.files = append(u.files, file)
	g.claim(file)
}

// addRest gives the suites, the directories' resources and then the assets their units, so
// that an asset's name gives way to the others.
func (g *grouping) addRest(members []string) {
	test := slices.ContainsFunc(members, g.p.isSuite)
	if test {
		g.reserved[g.p.defaultTestName()] = true
	}
	var assets []string
	for _, name := range members {
		switch {
		case g.claimed[name]:
		case g.p.isSuite(name):
			g.addFile(g.unit("suites"), name)
		case g.isAsset(name):
			assets = append(assets, name)
		default:
			g.addFile(g.unit(g.p.directoryUnit(path.Dir(name), test)), name)
		}
	}
	for _, name := range assets {
		g.addAsset(name)
	}
}

// directoryUnit names the unit of a directory's resources: a subdirectory's after its path
// below the package, the package's own after the package, or `fixtures` in a package of
// suites, whose test takes the package's name. A project's own directory has no name of
// its own to give, since its project takes it: its unit is `resources`.
func (p *packageFiles) directoryUnit(dir string, test bool) string {
	switch {
	case dir != ".":
		return targetName(dir)
	case test:
		return "fixtures"
	case p.prefix == "":
		return "resources"
	default:
		return targetName(path.Base(p.args.Rel))
	}
}
