// Package godot is a Gazelle language that declares Godot projects and content in
// Bazel. See docs/internal/gazelle.md for the design and directives.
//
// Sections: Language, Configuration.
package godot

import (
	"flag"
	"log"
	"maps"
	"os"
	"path"
	"path/filepath"
	"slices"
	"strings"

	"github.com/bazelbuild/bazel-gazelle/config"
	"github.com/bazelbuild/bazel-gazelle/label"
	"github.com/bazelbuild/bazel-gazelle/language"
	"github.com/bazelbuild/bazel-gazelle/rule"
)

// ==== Language ================================================================

const languageName = "godot"

// The kinds this language generates, and those whose targets it only indexes: add-ons and
// extensions, which scripts reach by their resource paths.
const (
	projectKind           = "godot_project"
	contentKind           = "godot_content"
	importKind            = "godot_import"
	addonKind             = "godot_addon"
	extensionKind         = "godot_extension"
	rulesGodotModule      = "autoload_rules_godot"
	rulesGodotDefs        = "//godot:defs.bzl"
	projectFile           = "project.godot"
	gdignoreFile          = ".gdignore"
	suiteBaseClass        = "GdUnitTestSuite"
	extensionDirective    = "godot_extension"
	formatDirective       = "godot_format_dep"
	importEditorDirective = "godot_import_editor"
)

type godotLang struct {
	language.BaseLang
	// The files of each directory that is no Bazel package, with those of its
	// subdirectories that are none either, relative to it; the nearest package above lists
	// them. Gazelle generates subdirectories first.
	pending map[string][]string
	language.BaseLifecycleManager
	// What the scanner found in each file, by its absolute path, and the scanner process.
	scans   map[string]scanned
	scanner *scanner
}

// NewLanguage is the entry point gazelle_binary calls.
func NewLanguage() language.Language {
	return &godotLang{pending: map[string][]string{}, scans: map[string]scanned{}}
}

func (*godotLang) Name() string { return languageName }

func (*godotLang) Kinds() map[string]rule.KindInfo {
	return map[string]rule.KindInfo{
		// A target a person renamed still matches by what it declares.
		projectKind: {
			MatchAttrs:     []string{"config"},
			NonEmptyAttrs:  map[string]bool{"config": true},
			MergeableAttrs: map[string]bool{"config": true},
			ResolveAttrs:   map[string]bool{"deps": true},
		},
		contentKind: {
			NonEmptyAttrs:  map[string]bool{"srcs": true},
			MergeableAttrs: map[string]bool{"prefix": true, "srcs": true},
			ResolveAttrs:   map[string]bool{"deps": true},
		},
		importKind: {
			NonEmptyAttrs:  map[string]bool{"srcs": true},
			MergeableAttrs: map[string]bool{"inputs": true, "prefix": true, "srcs": true},
			ResolveAttrs:   map[string]bool{"deps": true},
		},
		addonKind:     {},
		extensionKind: {},
	}
}

func (l *godotLang) Loads() []rule.LoadInfo {
	return l.ApparentLoads(func(string) string { return "" })
}

// ApparentLoads uses the apparent repository name of autoload_rules_godot.
func (*godotLang) ApparentLoads(moduleToApparentName func(string) string) []rule.LoadInfo {
	repository := moduleToApparentName(rulesGodotModule)
	if repository == "" {
		repository = rulesGodotModule
	}
	return []rule.LoadInfo{{
		Name:    "@" + repository + rulesGodotDefs,
		Symbols: []string{projectKind, contentKind, importKind},
	}}
}

func (*godotLang) Fix(*config.Config, *rule.File) {}

func (*godotLang) Embeds(*rule.Rule, label.Label) []label.Label { return nil }

// ==== Configuration ===========================================================

// A Godot project: the directory of its project.godot, relative to the repository's root,
// and its godot_project target.
type project struct {
	rel   string
	label label.Label
}

// The configuration of a directory.
type godotConfig struct {
	// Whether the language generates in the directory: `# gazelle:godot_extension
	// enabled|disabled`.
	enabled bool
	// The project the directory belongs to, nil outside every project.
	project *project
	importEditor string
	// Whether Godot skips the directory: it or a directory above holds a .gdignore, or its
	// name begins with a dot.
	ignored bool
	// The directory, relative to the repository's root, and the repository's name.
	rel, repo string
	// The targets that the files of a format need, by suffix: `# gazelle:godot_format_dep
	// .dart //path/to:extension`, such as the extension of a script language.
	formatDeps map[string][]label.Label
}

func getConfig(c *config.Config) *godotConfig {
	if gc, ok := c.Exts[languageName].(*godotConfig); ok {
		return gc
	}
	return &godotConfig{enabled: true}
}

func (*godotLang) RegisterFlags(*flag.FlagSet, string, *config.Config) {}

func (*godotLang) CheckFlags(*flag.FlagSet, *config.Config) error { return nil }

func (*godotLang) KnownDirectives() []string {
	return []string{extensionDirective, formatDirective, importEditorDirective}
}

func (*godotLang) Configure(c *config.Config, rel string, f *rule.File) {
	gc := *getConfig(c)
	gc.rel, gc.repo = rel, c.RepoName
	if f != nil {
		gc.applyDirectives(f.Directives)
	}
	dir := filepath.Join(c.RepoRoot, filepath.FromSlash(rel))
	switch {
	case exists(filepath.Join(dir, projectFile)):
		// Godot scans a project's root whatever it holds.
		gc.project = &project{rel: rel, label: label.New("", rel, gc.projectName(c, f))}
		gc.ignored = false
	case exists(filepath.Join(dir, gdignoreFile)) || isHidden(rel):
		gc.ignored = true
	}
	c.Exts[languageName] = &gc
}

func (gc *godotConfig) applyDirectives(directives []rule.Directive) {
	inherited := gc.formatDeps
	for _, d := range directives {
		switch d.Key {
		case extensionDirective:
			gc.enabled = d.Value != "disabled"
		case importEditorDirective:
			editor, err := label.Parse(strings.TrimSpace(d.Value))
			if err != nil || editor.Relative {
				log.Fatalf("%s: gazelle:%s needs an absolute editor label", gc.rel, importEditorDirective)
			}
			gc.importEditor = editor.String()
		case formatDirective:
			gc.addFormatDep(d, inherited)
		}
	}
}

// addFormatDep records the target a format needs from a directive's `<suffix> <label>`,
// for the directory and those below. The directives of a directory for a suffix replace
// those it inherits for it, and a directory's own config gets a copy first.
func (gc *godotConfig) addFormatDep(d rule.Directive, inherited map[string][]label.Label) {
	fields := strings.Fields(d.Value)
	if len(fields) != 2 {
		log.Printf("%s: gazelle:%s takes a suffix and a label, such as `.dart //path/to:extension`", gc.rel, formatDirective)
		return
	}
	dep, err := label.Parse(fields[1])
	if err != nil {
		log.Printf("%s: gazelle:%s %s: %v", gc.rel, formatDirective, d.Value, err)
		return
	}
	formatDeps := maps.Clone(gc.formatDeps)
	if formatDeps == nil {
		formatDeps = map[string][]label.Label{}
	}
	suffix := "." + strings.TrimPrefix(strings.ToLower(fields[0]), ".")
	if slices.Equal(formatDeps[suffix], inherited[suffix]) {
		formatDeps[suffix] = nil
	}
	formatDeps[suffix] = append(slices.Clone(formatDeps[suffix]), inRepository(dep, gc.repo, gc.rel))
	gc.formatDeps = formatDeps
}

// isHidden reports whether a directory's name begins with a dot, which hides it from Godot.
func isHidden(rel string) bool {
	return rel != "" && strings.HasPrefix(path.Base(rel), ".")
}

// projectName returns the name of the project's godot_project: the existing one's, else the
// directory's name.
func (gc *godotConfig) projectName(c *config.Config, f *rule.File) string {
	if f != nil {
		for _, r := range f.Rules {
			if isKind(c, r, projectKind) && strings.TrimPrefix(r.AttrString("config"), ":") == projectFile {
				return r.Name()
			}
		}
	}
	if gc.rel == "" {
		return "project"
	}
	return targetName(path.Base(gc.rel))
}

// isKind reports whether a rule is of the kind, or of the kind a map_kind directive maps it to.
func isKind(c *config.Config, r *rule.Rule, kind string) bool {
	if r.Kind() == kind {
		return true
	}
	mapped, ok := c.KindMap[kind]
	return ok && r.Kind() == mapped.KindName
}

func exists(name string) bool {
	_, err := os.Stat(name)
	return err == nil
}
