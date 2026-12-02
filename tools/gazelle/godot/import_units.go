package godot

import (
	"path"
	"strings"
)

// Import roots are separate units. glTF companion files are staged with their root.

// addGLTFs gives each glTF a unit with the buffers and images its importer reads.
func (g *grouping) addGLTFs(members []string) {
	for _, name := range members {
		if format(name) != ".gltf" {
			continue
		}
		if !g.claimed[name] && g.isAsset(name) {
			g.addGLTF(name)
		}
	}
}

func (g *grouping) addGLTF(name string) {
	u := g.addAsset(name)
	for _, member := range g.p.scans[name].Members {
		if file, ok := g.p.fileOf(member); ok && !g.claimed[file] {
			if u.kind == importUnit {
				u.inputs = append(u.inputs, file)
			} else {
				u.files = append(u.files, file)
			}
			g.claim(file)
		}
	}
}

func (g *grouping) isAsset(name string) bool {
	asset := g.p.isAsset(name)
	if !asset || !g.gc.replacement {
		return asset
	}
	importer := g.p.scans[name+".import"].Importer
	return importer != "keep" && importer != "skip"
}

func (g *grouping) addAsset(file string) *unit {
	u := g.unit(g.assetName(file))
	g.addFile(u, file)
	if g.gc.replacement {
		u.kind = importUnit
	}
	return u
}

// assetName names an asset's unit after its file, with the format when another unit has
// the name.
func (g *grouping) assetName(name string) string {
	base := path.Base(name)
	unitName := targetName(strings.TrimSuffix(base, path.Ext(base)))
	if _, taken := g.units[unitName]; taken || g.reserved[unitName] {
		unitName = targetName(base)
	}
	return unitName
}
