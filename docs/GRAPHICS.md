# Graphics: what's done, what to do next, and the tools for it

A plan for making Arcadia look refined and polished, written after auditing the game at several zoom
levels against a grand-strategy visual-quality checklist (foundations, design tokens, theme, map
rendering, post-processing, motion, verification). Ordered by how much each step improves the look
for the effort.

## Where the game stands

Already in good shape:

- **Design tokens** (`ui/style/tokens.gd`): one palette, type scale (Cinzel titles, Alegreya Sans
  body with tabular figures), spacing, radii and motion durations, with the art direction written
  at the top ("a war-room table after the fire").
- **Themed UI**: generated textures for panels, buttons and tooltips (`tools/make_ui_art.py`),
  generated icons (`tools/make_icons.py`), a top bar, outliner and tooltips in one style.
- **Map shader** (`shaders/map.gdshader`): province-index technique with a palette texture, two
  border tiers, hover and pulsing selection highlights, occupation stripes, a paper grain, a water
  shimmer, and the Black Moon and Eschaton effects.
- **Regression screenshots** (`tools/ui_snapshots.py`) to catch layout breaks.

### Done in this pass

| Problem | Fix |
| --- | --- |
| Every border and coastline was a pixel staircase when zoomed in, the most "unfinished" thing on screen | Borders are now drawn from a baked **distance field** (`map/<layer>_fx.png`, made by `tools/make_map_fx.py`), anti-aliased with `fwidth`: smooth curves at every zoom, a steady width on screen, a smoother field when zoomed in, and nation borders in one ink colour so the fill colours' staircase never shows. This is the technique Paradox games and most EU4-style renderers use. |
| The land was flat colour: mountains were brown blobs | **Relief shading** baked into the same texture: a height field from each province's terrain (mountains high and ridged, hills rolling, plains flat), blended across province lines, lit from the north-west like a hand-drawn map's hill shading. |
| Zoomed out, the world ended in a hard line with flat blue beyond | The map's north and south edges (and all of the sky layer's) **fade into the open sea or sky**. |
| Giant nation names sat on top of province names when zoomed in | Nation names **fade out** between zoom 1.6 and 2.8. |
| Zoomed out, unexplored land was carpeted with "?" marks | The "?" fades in only once you're close enough to read the land. |
| The land was one flat colour per terrain type | **Terrain materials**: six seamless tiling textures painted procedurally in the map's palette (`tools/make_terrain_materials.py`: grass, forest canopy, rock, snow, sand, a patchwork of fields), blended by masks baked from each province's terrain with ragged, noisy edges, snow on the high peaks and bare rock on steep slopes (`tools/make_map_fx.py`). The nation colours take their light and texture from the ground beneath, so forests and mountains read through them; uncolonised land shows its terrain almost fully, like EU4. The tiles repeat a whole number of times around the world (no seam where it loops), are sampled twice at an offset to hide the repeat, and fade into their average colour when zoomed out (mipmaps). |
| The sea was a flat painted blue | **Water with depth**: distance from land is baked into `fx.png`'s alpha (`tools/make_map_fx.py`), and the shader colours the sea from turquoise shallows over the shelf to the deep ocean. Up close, two layers of a tiling wave texture (`assets/terrain/water.png`) drift against each other and catch the light with small glints, and a broken line of foam comes and goes along the shore; both fade out as you zoom out, so the far view stays calm. Coasts are drawn as the same centred ink line as nation borders, so both sides are smooth, and the open sea past the map's edge matches the deep ocean. |

`tools/build_world.py` re-bakes the effects texture after rebuilding the map, and the sim test
checks it matches the map's size.

## Next steps, in order

### 1. Terrain materials: done, and how to take them further

Done (see the table above), with procedurally painted textures. To push them further: hand-paint or
stylise replacements at 512 x 512 (same file names in `assets/terrain/`, seamless, mipmaps on);
[Material Maker](https://www.materialmaker.org) (a free procedural texture tool built on Godot) or
CC0 textures from [ambientCG](https://ambientcg.com) and [Poly Haven](https://polyhaven.com),
painted over in Krita to match the palette, are good sources. More materials (jungle, volcanic ash,
the anomalous lands) need another mask channel in `tools/make_map_fx.py` and a sampler in the shader.

### 2. Water with depth: done

See the table above. Possible next touches: river mouths and lakes in a lighter, greener tone; the
Deep Blue (Oceania's realm) drawn darker and with a glow from the sunken cities; and the waves
following the wind of the season.

### 3. A paper map when zoomed out

Victoria 3 and CK3 switch from the terrain map to an illustrated **paper map** when zoomed out,
blending between them. Arcadia already has a paper grain and a vignette; push it further at low
zoom: desaturated terrain, ink-hatched coasts, a compass rose and decorative sea labels. Pass zoom
into the shader (it already is) and blend the two looks.

### 4. Map decorations

Scatter small drawn mountain peaks and tree clumps on mountain and forest provinces (one
`MultiMeshInstance2D` per kind, so it stays cheap), and draw a few rivers as smoothed polylines.
This is what makes a strategy map read as a place rather than a chart.

Tools: [Krita](https://krita.org) or [Inkscape](https://inkscape.org) for a small sprite sheet in
the map's ink style; or render them from simple shapes in Python like the UI art.

### 5. Nation identity: flags and coats of arms

Every nation is a colour swatch today. A flag or coat of arms per nation (in the top bar, nation
picker, country window, army counters and on the map at the capital) gives the world identity
fast. A small procedural heraldry generator (field, division, charge, tinctures from the nation's
colour) in `tools/` would cover all 20 nations and any added later.

### 6. Units

Replace the army counters with small standing figures or banners in the nation's colours, with a
marching animation along the path. Blender can render a few figures to sprites if 3D is easier than
drawing.

### 7. UI finish

- A custom tooltip (`_make_custom_tooltip()`) that uses the theme everywhere, including on map hover.
- Check every control has normal, hover, pressed, disabled and focus styles (OptionButton popups and
  scrollbars are the usual misses).
- One open and close animation for every window (fade plus a short slide, `Tokens.DUR_NORMAL`), and
  numbers that count up in the top bar when they change.
- A reduced-motion setting.

### 8. Post-processing, and the renderer trade-off

The project uses the **Compatibility** renderer (OpenGL), which runs on old and low-end GPUs.
Godot's 2D HDR glow needs the Forward+ or Mobile renderer, so subtle bloom on capitals, the Black
Moon and the portal means giving up some compatibility. Without switching, a full-screen
`ColorRect` shader on its own CanvasLayer can still do colour grading (warmer in peace, desaturated
in war), the vignette and the Eschaton's film grain.

### 9. Colour and accessibility pass

Check nation colours against each other and the terrain at both zoom extremes, keep saturation
moderate so borders and labels read on top, and make sure map modes differ by more than hue
(stripes, patterns or icons) for colour-blind players.

## Tools

| Tool | Use | Cost |
| --- | --- | --- |
| Python (numpy, scipy, Pillow), already used here | Baking map data: distance fields, relief, masks, sprites | Free |
| [Godot Shaders](https://godotshaders.com) | A library of community shaders (water, post-processing, outlines) to learn from | Free |
| [Material Maker](https://www.materialmaker.org) | Procedural tiling textures in a consistent painted style | Free |
| [ambientCG](https://ambientcg.com), [Poly Haven](https://polyhaven.com) | CC0 photo-based textures to stylise | Free |
| [Krita](https://krita.org) | Hand painting map art, decorations, illustrations | Free |
| [Inkscape](https://inkscape.org) | Vector icons, heraldry, map ornaments | Free |
| [Blender](https://www.blender.org) | Rendering unit figures or 3D assets to sprites; assets for the 3D globe | Free |

Several Godot asset-library packs bundle post-processing and "game feel" shaders (screen effects,
outlines, hit flashes). They're quick to try, but check each one's Godot version before adopting it.

## Further reading

- [Optimized Gradient Border Rendering in Imperator: Rome](https://intel.com/content/www/us/en/develop/articles/optimized-gradient-border-rendering-in-imperator-rome.html) (Intel and Paradox)
- [Creating a basic Grand Strategy renderer inspired by Europa Universalis 4](https://tycro-games.github.io/posts/Creating-a-basic-Grand-Strategy-renderer-inspired-by-Europa-Universalis-4) and [Basic texturing for grand strategy games](https://tycro-games.github.io/posts/Basic-Texturing-for-Grand-Strategy-Games-Using-Europa-Universalis-IV-Files)
- [Silkroads: an EU4-style province shader](https://thomas-slade.squarespace.com/development-blog/2019/6/4/silkroads-europa-universalis-iv-style-province-shader)
- [Province borders with distance fields](https://godotforums.org/d/25897-province-borders-w-distance-fields) (Godot forums)
- [Crusader Kings III Dev Diary #177: A Fresh Coat of Paint](https://devtrackers.gg/crusader-kings/p/3c2f2816-dev-diary-177-a-fresh-coat-of-paint) (terrain masks and the paper/terrain blend)
- [Victoria 3 Dev Diary #49: Graphics Overview](https://www.paradoxinteractive.com/games/victoria-3/news/dev-diary-49-graphic-overview) (the illustrated paper map)
