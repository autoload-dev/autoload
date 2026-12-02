package godot

import (
	"regexp"

	"github.com/bazelbuild/bazel-gazelle/rule"
)

// keepsDeps recognizes Gazelle's `# keep` on deps or its value.
func keepsDeps(r *rule.Rule) bool {
	value := r.Attr("deps")
	if value == nil {
		return false
	}
	if rule.ShouldKeep(value) {
		return true
	}
	comments := r.AttrComments("deps")
	for _, comment := range append(comments.Before, comments.Suffix...) {
		if keepComment.MatchString(comment.Token) {
			return true
		}
	}
	return false
}

// Gazelle's `# keep`, alone or with a reason after `keep: `, as rule.ShouldKeep reads it.
var keepComment = regexp.MustCompile(`^#\s*keep(: .*)?\s*$`)
