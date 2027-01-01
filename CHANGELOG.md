# HandPaint changelog

Newest first. Every update gets an entry here. Details and examples stay in README.md.

## 0.1.18 (01/01/2027) - F's rock sheets

Not on main yet, waits for F's yes.

Added
- Twenty-one alphas `van_da_*`: the seven rock sheets F gave, each as `_khe` (dark gaps), `_sang` (light lines) and `_xam` (the whole sheet
  round middle grey). README, "Rock sheets". `tools/import_rock_sheets.py` makes them again. They are the pictures of the package
  HandPaint_Alpha_Van_Da_v1.0, but their outermost 3 to 6% fade out: the gaps ran to the border and a dab ended in a straight cut.
- Fourteen brushes, one for each `_khe` and `_sang`, so they can be picked in the web editor. The sheets F wants used lightly start thin.
- `chisel_stamp` takes one of the `_xam` sheets as its `picture`. The web editor has a list "Ảnh" and a slider "Độ nghiêng" (`turn`) for it, with
  the older pictures too.
  A sheet lies the way it is drawn. The older shaded pictures lie mirrored left to right, so their painted light comes from the other side;
  found here and left alone, because putting it right changes finished work.
- Guide in Vietnamese `docs/huong_dan_da_deo.md` has a part on them.

What changes in finished work
- Nothing. No older brush, alpha or smart material was touched, and `chisel_stamp` gives the same picture for the older ones.

Not tried: Unity, a real browser.

## 0.1.17 (01/01/2027) - soft grass rim

On main since 01/01/2027.

Added
- Brush `co_vien_mem` (Viền cỏ mềm): one stroke along the border of painted grass melts it into the stone. Made after the rim F approved
  on block M5: the same soft clumps, about as thin (on a flat trial 36% mean cover inside the rim, M5's dabs 38%). The clumps lie along the
  stroke, so none sticks out across the border, and seven pictures, mirrored by lot, keep it from repeating. README, "Soft grass rim".
- Fourteen alphas `grass_rim_01` to `07`, each as `_shade` (thin) and `_shape` (dense). They are the 22 rim tips the block team used, without
  the mirrored copies, plus the thin small clumps M5 used beside them. Their outermost pixels now fade to nothing, so no dab shows a
  straight border. `tools/import_grass_rim.py` makes them again from F's picture.

What changes in finished work
- Nothing. No older brush, alpha or line of paint code was touched.

Not tried: Unity, a real browser.

## 0.1.16 (01/01/2027) - grass brushes

On main since 01/01/2027.

Added
- Twelve grass brushes, cut from the eight pictures F separated. README, "Grass brushes".
  - For masses: `co_mang` (Cỏ mảng), `co_mang_sang` (Cỏ mảng, lớp sáng), `co_nhanh_le` (Nhánh cỏ lẻ).
  - Accents from the side: `co_cum_dai` (Cụm cỏ dài), `co_bui` (Bụi cỏ đứng, three tufts by lot), `co_ba_la` (Mảng cỏ ba lá),
    `co_bui_ba_la` (Bụi cỏ có ba lá), `bui_la_hoa` (Bụi lá và hoa).
  - Accents from above, turned freely: `rai_co_ba_la` (Rải cỏ ba lá), `la_ba_la_le` (Lá cỏ ba lá rời, four leaves by lot),
    `rai_la_nhon` (Rải lá nhọn), `bui_la_nhon_le` (Bụi lá nhọn rời, four tufts by lot).
- Forty alphas: twenty pieces, each as `_shape` and `_shade`. The grey smudges, the star of the image tool and stray dots are left out,
  and so are the clover drawings inside the two masses; faint leaves of the scatters are lifted to the light of the others.
  `tools/import_grass_brushes.py` makes them again.
- Brush fields: `tips` (several pictures, one by lot per dab), `flip` (mirror some dabs), `lay` `"flat"` (a picture runs on over a
  bevel without a break, and stands upright on a wall). In the stroke, in `brushes/presets.json` and over MCP; the web editor's live
  preview shows lot and mirror, the painted result may pick another picture than the preview did.

What changes in finished work
- Nothing. The eleven older brushes paint the same coverage, texel for texel.

Not tried: Unity, a real browser.

## 0.1.15 (01/01/2027) - wide patches of light on the corners of stones

On main since 01/01/2027.

Added
- Generator `chisel_patches` and layer 10a in `chisel_rock` ("mảng sáng lớn ở góc đá"), on by default, after the projected picture
  F showed. A patch of light on the top of a stone, widest at a corner toward the light, running out along the two edges, with
  a narrow strip down the upright edge. Lower edges, notches and corners turned from the light have none. It lies under the thin edge
  light, which stays as it is.
- F's wishes: a little crisp, not cut out like cel shading, soft at the border, not too strong. `crisp` 0.70 and `amount` 0.86
  are the look F picked ("bản A") from five; each has a slider in the web editor.
- A second look, off ("bản D"): layers 10a2 and 10a3, both on with 10a off. 10a2 (`chisel_patches_warm`) paints the patch as the
  stone's own colour, lighter (`lift` 0.14) and toward peach (`warm` 0.035); 10a3 takes tops and lit sides 11% down round it. Measured on
  the projected picture, a patch is 1.26 times as light as its top; 10a gives 1.14, 10a2 with 10a3 gives 1.23. Stronger: `lift` 0.20
  and `amount` -0.17 in 10a3.
- Guide in Vietnamese `docs/huong_dan_da_deo.md` has the new layers.

What changes in finished work
- Projects already painted with `chisel_rock` stay as they are. Applying it again, or to a new block, now brings the patches; switch
  layer 10a off for the picture of 0.1.14, texel for texel.
- Nothing else. No other generator or smart material was touched. `chisel_rock` has 23 layers, six of them off.

Not tried: Unity, a real browser.

## 0.1.14 (01/01/2027) - chiselled hand-painted rock

On main since 01/01/2027, together with 0.1.13.

Added
- Smart material `chisel_rock` ("Đá đẽo vẽ tay"), after F's rock picture. 20 layers, four of them switched off: a wide and
  narrow edge light with chipped corners (layer 10), a strip of chipped edge (layer 10c), one large gash (layer 07b) and
  cracked slabs laid large and light on the three largest faces (layer 07c). The edge light approved on 24/12 stays
  the default. `std_rock` has not changed.
- Seven generators, all read from the flat faces of the low poly (README, "Chiselled rock"):
  - `chisel_light`: one tone per face. Light from one side, from one side and turning with you round the back (`mixed`), or
    the same on all four sides (`view4`).
  - `chisel_facets`: splits a big face into two painted facets at most; some borders become cracks with a lit lip. Adds thin
    straight cracks from the rim of a face (`splits` per m2) and a few from pictures (`stamps` per m2).
  - `chisel_strokes`: gouache strokes that run down each face in a few hues and stop at its border.
  - `chisel_grooves`: ink line, a flat shadow on one side and a lit lip where stones meet. Finds creases of the low poly, lines where separate
    pieces cut through each other, and grooves that only the high poly has.
  - `chisel_edges`: edge light of uneven width, never broken, with chips. Off in `chisel_rock`.
  - `chisel_stamp`: a large shaded picture (gash, broken rock, rubble) on the biggest faces. Off in `chisel_rock`.
  - `chisel_strip`: a painted strip of chipped edge along the convex edges that face the light, in four levels. Off.
  Places are drawn by lot on the mesh, so 512, 1K and 4K get the same strokes, facets and cracks.
- Mask nodes `noise`, `alpha` and `layer` (another layer's cover, colour or result; a switched-off layer can serve as a map),
  and filters `blur`, `warp` and `slope_blur` on any node. README, "Mask nodes". A layer that a mask reads cannot be removed
  or moved above it.
- `hp ref compare` also measures four light steps and the width of the dark lines against the picture, with a hint for each.
- 117 alpha files cut from the 45 pictures F gave: gouache strokes (four of them straight and narrow, `gouache_straight_*`),
  four strips of chipped edge (`edge_strip_*`), chips, cracks, gash, broken rock, colour patches, washes, five
  grains. `tools/cut_alpha_sheets.py` cuts them again from the originals. Cracks and stamps come as two files: `_shape` (where)
  and `_shade` (how light, 0.5 = leave the stone as it is).
- `crack_frame_light_use` (a frame full of large cracks) is in the library only. F: use it lightly, if at all. No material uses it.
  `stamp_diagonal_01` (one large diagonal crack) is in the library too; choose it as `picture` of `chisel_stamp`.
- Three or more alphas in your own library whose names start with `gouache`, `crack_main` or `chip_corner` replace the built-in
  set of that kind.
- Web editor: sliders and a light choice for the chisel_* layers.
- Guide in Vietnamese: `docs/huong_dan_da_deo.md`.

Second round, after F's notes on the first pictures (same day, before any merge)
- Faces that lie nearly flat together are one surface, and small ones join their neighbour, never across a groove. The top of
  the test pillar went from seven facets to one; the whole pillar from 109 faces to 66.
- The back no longer has dark patches beside light ones: `mixed` blended two lights and the second one jumped from dark to lit
  between faces of nearly the same direction. It is now one curve round the block. The violet rim is weaker (0.8 -> 0.5).
- Faces side by side differ more in tone where the mesh bends more, and hardly where it is nearly flat.
- Grooves: a thin unbroken line with a shadow on one side only, found at every hollow border of the low poly. Lines that only the
  high poly has follow their middle (they came out as combs) and run out thin.
  Hooks at the end of a line and lone specks are left out, and the inside of a deep gap is plain dark.
- Strokes: flat patches with a clear edge in place of smeared bristles, calmer on tops. The four straight strokes
  are drawn together with the older thirteen; a narrow tip makes a longer stroke.
- The edge light stays as it was (F: soft, as in picture 7).

What changes in finished work
- Nothing. No existing generator, smart material or default was touched; old stacks evaluate to the same picture.

- Test `test_shader_sync`: a gap under one level of 255 on screen now counts as equal. It tries the looks on every palette in
  the library in turn, and one more palette moved an older one (almost no blue) onto a setting where 0.07 of a level read as 0.7%.

Not tried: Unity, a real browser.

## 0.1.13 (29/12/2026) - six known bugs

Fixed
- `hp new` and `hp bake` stalled on some high polys, like a wall of horizontal planks. Blender's vertex weld takes time by
  the square of the vertex count when the vertices come sorted, as the glTF importer leaves them. Meshes above 100 000
  vertices are now shuffled first. The plank wall of the wood kit (850 000 vertices): `hp new` 322 s -> 27 s. Same mesh.
- `std_grain` turned the grain sideways on short pieces when several shared one texture. A few rays of the position bake slip
  past a piece and read another one metres away, and 2% of such texels turned a table leg of the wood kit by 25 degrees.
  They now take their place on the low poly.
- `std_grain` drew the same strip of grain on every side of a round piece, so knots came in mirrored pairs. Logs, turned legs
  and pegs now get one sheet of grain rolled round them, closed without a seam. Square legs whose knots showed on all four
  sides have them on two.
- Cracks moved when the texture size changed, for the `cracks` generator and the `auto` cracks of `std_rock`, `std_rock_grass`
  and `std_wall`: their places were drawn by lot among the texels. They are now placed on a 1024 bake at every size, so
  512, 2K and 4K get exactly the cracks of 1K.
- Pieces of a high poly keep their number when a larger texture shows more of them, so their tone and grain stay.
- Unity shader: no vertex colour and no normal map. `HandPaint/Painted` has a switch for each, off by default. See README,
  "Vertex colour and normal map". `hp_material.js` has the same.
- Unity script: a normal map placed under Assets/HandPaint was imported as a colour picture. It is left alone now.

What changes in finished work
- Unity materials: nothing until a switch is turned on.
- Cracks at 1K: the same as before. Lines already drawn by `auto`, and `cracks` pictures of older versions, stay where they are
  on a new bake at any size. Applying a smart material again at a size other than 1K moves them once, to the 1K places.
- Wood (`std_wood`, or a layer with `std_grain`): round pieces, and pieces whose grain was turned, look different after a new
  bake, `hp smart regen` or `hp smart apply`. Other planks keep their picture, but for single texels the bake had misread.
- Nothing is repainted by itself. To keep a finished texture, do not bake or regenerate that project.

Good to know
- At a size other than 1024 the first cracks need a second small bake: half a minute to a minute and a half, once per bake.
- Maps imported from another program cannot be baked again at 1024: there the cracks still depend on the size.
- The brush dabs of `std_strokes` are still placed by texel and shift between sizes.
- The shader and the script were not compiled in Unity here. All five passes went through the Slang HLSL compiler with
  stand-ins for the URP library.

Tests: `tests/test_six_fixes.py`, three more in `tests/test_shader_sync.py`.

## 0.1.12 (26/12/2026) - wrap mode of exported textures

Fixed
- Unity: every import set the texture to Clamp, so wood grain, plaster and roof strips that repeat sideways were smeared,
  and Repeat set by hand in the Inspector went back to Clamp on the same import. `HandPaintPostprocessor.cs` now leaves
  the wrap mode alone on import and keeps the one you set by hand.

Added
- `hp export unity` works out the wrap mode per texture and axis and writes it in `<id>.handpaint.json` (`wrap_u`, `wrap_v`).
  Repeat when the UVs go outside 0..1 by more than 1%, or when faces reach both borders and the picture goes on across the
  border on at least 60% of those rows (a sheet of strips). Clamp otherwise.
- `Tools > HandPaint > Reset Selected Materials To Export` also puts the wrap mode of their texture back.

Good to know
- Assets exported before need one new export. The materials, the prefab, all file names and the shader stay as they are.
- It can be wrong for a strip sheet with less than 60% seamless strips, or one whose faces stop before the border: it gets
  Clamp. Set Repeat by hand once, it stays.
- Files put under Assets/HandPaint by hand, not by the export, keep their own wrap mode.
- The script was not compiled in Unity here.

Tests: `tests/test_wrap.py`.

## 0.1.11 (26/12/2026) - the Unity shader that follows the scene light

Changed
- `handpaint/unity/HandPaintPainted.shader` is now F's version, the one used in the Unity project: it follows the colour and
  intensity of the main light, the ambient colour and extra lights, and has `_Cull` per material (0 = two-sided). New
  properties: `_LightResponse`, `_AmbientResponse`, `_AmbientReference`, `_Cull`. Every old property keeps its name and
  default. Until now each `hp export unity` copied the old shader over it.
- Web preview and `hp_material.js` use the same light formula. Under a white light of intensity 1 and ambient 0.5 0.5 0.55
  the picture is the same as in 0.1.10.

Added
- Editor, "Shader game" tab, with the game light on: "Thử đèn như trong Unity" sets the main light's colour and intensity and
  the ambient colour. For looking only: nothing is saved in the project or exported.
- `hp_material.js`: `setGameLight(THREE, root, {light_color, light_intensity, ambient_color, light_response, ambient_response})`.

Fixed
- Violet shadows on green or orange paint (the three anime looks, or `cel_shadow_mix` above 0): the new shader showed the
  colour up to 26 levels of 255 off under neutral light, in the channel where the shadow colour is stronger than the paint.
  `HpLight` keeps it exact. Palettes without that are not affected.

Good to know
- The web preview does not simulate extra lights. The outline does not follow the light, in Unity either.
- Not compiled in Unity yet. `hp export unity` still sets textures to Clamp.

Tests: `tests/test_shader_sync.py` (7 tests) reads the formulas out of both shaders and compares them as numbers.

## 0.1.10 (24/12/2026) - fixes from the 0.1.7 review

Fixed
- `hp basecolor import`: several pictures imported one after another now stack in import order, the last on top. They used
  to go in reverse, so an overlay ended up under the picture it belongs on. `--index` still places one by hand; the MCP
  tool has `index` now too.
- Editor: the game light stays on after closing or reloading a project, remembered per project in the browser. A project
  with a `cel` look opens in game light the first time.
- `hp bake --maps ...` and `hp bake-import` keep the records of the maps they did not touch, with paths relative to the
  project. They used to drop them, and `export` or a smart material then missed those maps.
- Baking or importing some maps at another size than the ones kept is refused (`mixed_bake_size`) and changes nothing. It
  used to be accepted and broke the next smart material. Bake all maps to change the size.

Added, off by default
- AO that stays dark in crevices, for a project with a high poly. In `project.json`, `bake`: `"ao_mode": "even"` (equal share
  of open directions around the true normal) and `"projection": "nearest"` (each texel reads the high surface next to it
  instead of one fixed 2 cm ray distance; all maps gain from it). Optional `"ao_contact"` 0 to 1 darkens contact lines.
  A bake takes about 2.3 times as long on a rock block, 4 times on a high poly of 1.6 million triangles.
- Pieces laid over each other, like roof tiles, read the piece on top; the first trial left black specks there.
- With it on, the light line of `std_roof_tile` shows a little more on small dents of the tiles. Not tuned yet.

Tests: `tests/test_bug_fixes.py` (7 tests), `tests/light_restore.mjs` (needs node, skipped without it).

## 0.1.9 (24/12/2026) - standard stylized material library

Added
- Smart materials `std_rock`, `std_rock_grass`, `std_wall`, `std_roof_tile`, `std_wood`: one slot, one shared order of ten
  layer groups (approved 24/12): base, position gradient, rust, one tone per piece, dark form, light form, grain of the
  kind, dark line, light line, cover. Rock and wall also get cracks. Written by `tools/make_std_library.py`.
- `hp smart apply NAME P --to Roof`: put a smart material on one material and keep the layers of the others, so a house can
  carry a wall and a roof material. A one-slot smart material goes on several at once: `--to Wall,Tower`. MCP: `to`. Editor:
  a checkbox, on by default when the set has two materials or more.
- Bake maps `relief` (how far the high poly stands out of or sinks under the low face) and `part` (which stone, tile or
  plank), both made with `position`, without an extra bake pass.
- Image layers of kind `mask`: the picture is only a grey mask and the colour is a palette role, so a new palette recolours
  rust, form, lines and grass at once (about a second at 1024), nothing is made again.
- Generators `std_form`, `std_part_tone`, `std_part_gradient`, `std_rust`, `std_line`, `std_grain`, `std_glaze`, `std_strokes`,
  `std_cover`, `std_cover_tone`. `std_line` reads curvature from the normal and position bakes: thin even lines.
  `std_cover` leaves faces narrower than `min_width` bare (stair treads), but for their back corner.
- Layer `crack_lines`: `auto` = a recipe for the first cracks of a new model, drawn with the crack brushes. They are
  ordinary crack lines: remove or redraw any of them. Smart materials keep the recipe, not the lines.
- Tests: `tests/test_standard.py`.

Changed
- `hp new --high`: when the high poly is made of four loose pieces or more, the bake radii follow the width of one piece
  instead of the whole model. `--bevel`, `--ao-distance`, `--curv-distance` still win. Existing projects keep theirs.

Good to know
- A fused high poly has no pieces to tell apart: tones then follow the loose pieces or flat areas of the low poly.
- Projects baked before 0.1.9 work without a new bake; bake again to get `relief` and `part`.

## 0.1.8 (24/12/2026) - soft material borders, crack brushes, reference picture camera

Added
- Layer `material_blend`: a soft border between two materials, worked out from the colours below on every evaluate, so
  it follows colour changes. Styles `brush` (ragged, default), `fade`, `steps`. Its size follows the model.
- Layer `crack_lines` and `hp crack add | list | remove | level | brushes`: cracks as lines on the model drawn with a crack
  brush (5 in `brushes/cracks.json`, a project can add its own), dark core and thin light rim from the colours below.
  Level `nhat` is 30% fainter at half width, the strength picked for the 27 terrain blocks.
- `hp camera solve | list | remove`: the camera of a reference picture from 6 or more point pairs. Any command that takes
  a camera can use it, `hp preview` included.
- Editor: tool "Vết nứt" (draw, delete, match a reference picture and trace over it) and plain controls for both layers.
- MCP: `crack_add`, `crack_list`, `crack_remove`, `crack_level`, `crack_brush_list`, `camera_solve`, `camera_list`; cameras are
  no longer limited to the built-in names.
- Tests: `tests/test_blend_crack.py` (9 tests), one more each in `test_server.py` and `test_mcp.py`.

Changed: looks can leave the painted texture alone
- `hp look apply NAME --only display` changes the game light, outline and light steps only; the texture, layers, palettes and
  style knobs stay as they are, pixel for pixel. `--only all` is the old behaviour. Without `--only`, a project that shows an
  imported picture gets `display` (and says so), any other project gets `all` as before. Editor: a checkbox above the looks.
  MCP: `look_apply` takes `only`. Tests: `tests/test_look_display.py`.

Good to know
- The parts that depend only on the mesh are kept in `cache/<set>/` (up to about 40 MB per border at 1024); the first
  evaluate after adding a border takes a few seconds longer.
- `material_blend` needs two materials in the set. Smart materials keep it and leave crack lines out.
- Existing projects give the same texture as before, pixel for pixel, until one of these layers is added.

## 0.1.7 (24/12/2026) - two terrain smart materials

Added
- Smart materials `terrain_cliff_mossy` (warm brown cliff, colour-only moss on tops) and `terrain_rock_bare` (grey
  brown rock, no moss), 16 layers each, one slot `main`. From the method approved on the 27 terrain blocks (23/12,
  skill terrain-block-complete): dark foot and light top over the whole height, light thin cracks, highlights that
  take their colour from the stone under them.
- Generator `edge_line`: a thin unbroken highlight on the mesh's convex edges, kind light (it brightens the colour
  below), fainter on soft bends, a dab at corners, a soft glow from the curvature bake, none in crevices or on the
  ground rim.
- Generator `brush_patches`: large flat brush patches with clean rims in tones near the stone.
- `rust` / `moss` / `dirt`: `up_only` (0 = off) keeps the patch on faces turned up, hanging unevenly over the rim by
  `overhang` metres; `coverage` is then the share of those faces.
- `cracks`: `start_on: "edges"` starts each crack on a level edge or split, wide there and thinning to a point.
- Smart materials can hold `"scale_noise": true`: `--scale` then also sizes the noise of colour variation, brush
  breakup, cavity and edge layers. On in the two new ones only.
- Tests: `tests/test_terrain_smart.py` (6 tests).

Changed against the skill's own two files
- The skill paints moss, cracks and highlights per block from its sample picture. Its smart material files had
  general generators there, which gave broken white highlights and moss down the walls, so those layers use the
  new generators above.

Fixed (new generators and `up_only` only)
- Texels whose high-poly bake ray hit another part of the model, and bake padding, no longer count as faces turned
  up. Existing generators read the bakes as before, so shipped and saved materials look the same.

Not carried over
- Cracks read off a sample picture, softened chips (layer 07c), stream bed, paving, and the tint fitted to each
  sample. Paint these per model. Layer 06 paints the light direction into the texture: lower it or turn it off for
  models that get rotated in the scene.

## 0.1.6 (22/12/2026) - material from a reference picture, new rust, stylized presets

Added
- `hp ref analyze | draft | compare` (`handpaint/reference.py`): a reference picture of a material becomes a first
  layer stack for one material of a baked model (palette, colour drift, fine detail, form light, cavity, edge, one
  weathering layer per accent colour), the palette is fitted to the picture's tones, and `compare` scores the
  texture against the picture with hints and a side-by-side picture. `--save-as` keeps it as a smart material.
  Draft + fit is one undo step.
- Generators `rust`, `moss`, `dirt` (`handpaint/weathering.py`): weathering placed on the form (hollows, edges,
  bottom, top, clusters), shaped by the FieldKit masks, exact coverage, ragged rims, speckles, streaks down walls
  found by looking up the mesh, thin rims and dense core, colour ramp halo/body/core, `bands` for painted steps.
- MCP tools `reference_analyze`, `reference_draft`, `reference_compare`, `material_guide`; MCP prompts
  `material_from_reference`, `stylized_material`. `reference_*` return pictures.
- Agent guides `docs/agent/stylized_material_workflow.md` (stylized workflow as done in Substance Painter, mapped to
  HandPaint layers), `material_from_reference.md`, `stylized_presets.md`.
- 4 shipped smart materials: `stylized_rusty_iron`, `stylized_stone_blocks`, `stylized_mossy_rock`,
  `stylized_wood_planks`; `tools/make_stylized_presets.py` builds them again.
- FieldKit 01 library from branch `codex/handpaint-020-fieldkit`: 28 textures, 4 masks (moss, rust, dust, chips),
  28 palette presets, `library/fieldkit01.json`, `library/FieldKit_01.jpg`, `FIELDKIT.md`. Library files only;
  the 0.2.0 ink bake stays on that branch.
- Tests: `tests/test_reference.py` (6 tests).

Fixed
- `hp palette extract` (k-means start) failed with "Probabilities contain NaN" on a flat painted picture with fewer
  distinct colours than clusters.

Not changed
- `rust_variation` (used by `terrain_rock_grass_m05`) works as before, so the approved M05 texture is unchanged.

## 0.1.5 (22/12/2026) - smart materials

Added
- Smart materials: `hp smart save-from P.hpp --as NAME` saves the whole layer stack of a texture set (layer order,
  blend, opacity, enabled, masks, every parameter, per-material settings, palettes, joint patterns, style knobs and
  look). `hp smart apply NAME NEW.hpp` puts it on another model after `hp new` + `hp bake`, in one undo step.
  Also `hp smart list`, `show`, `delete`, `regen`, `generators`. Stored in `<library>/smart/<name>/`.
- Generated image layers: an image layer can hold `params.recipe`, and its picture is made from the project's
  bakes and mesh, so a smart material makes it again on the new model. 7 generators, ported from the M05 terrain
  texture method: `rust_variation`, `face_patches`, `grass_patches`, `grass_overhang`, `cracks`,
  `edge_highlight_mesh`, `hand_line`.
- `apply` maps material slots by name, else in order, or with `--map slot=material,...`. `--scale auto` (default)
  sizes cracks, patches, grass rims and edge bands by the model's size against the one it was saved from.
- Shipped smart material `terrain_rock_grass_m05` (12 layers, slots rock and grass), from the 9-layer method
  approved on terrain block M05.
- Web editor: section "Smart material (cả chồng lớp)" in the Library tab (apply with slot choice and detail size,
  save the current stack); image layers with a recipe get a "Tính lại từ bake" button.
- MCP tools: `smart_list`, `smart_show`, `smart_generators`, `smart_save`, `smart_apply`, `smart_regen`.
- `handpaint/meshio.py` reads `mesh/<name>.glb` without Blender.
- Tests: `tests/test_smart.py` (10 tests).

Changed
- `hp bake` makes the generated image layers of the set again after a bake.
- `hp layer add` / `hp layer update` with a recipe make the picture at once.

Not carried over by a smart material
- Hand strokes (`paint` layers, carving) and pictures painted for one UV layout. `save-from` lists them under
  `dropped`; `--keep-uv` keeps them for a model with the same UVs.

Known differences
- Rebuilt on M05, the result matches the approved texture to within 1 colour level, except the rock face
  patches layer: faces get their random value by position instead of by face order in the OBJ file.

## 0.1.4 (20/12/2026) - output QC v01
BaseTex to MainTex preset (`stack init --preset maintex`), padding no longer painted from empty bakes, bake radii in
metres (`--ao-distance`, `--curv-distance`, `--bevel`), clearer `hp new` errors, file paths relative to the folder
`hp` was started in, `hp doctor` without packages. Details: README "Changes in 0.1.4".

## 0.1.3 (19/12/2026)
One shared Python environment for every HandPaint version; `hp doctor` and `kiem_tra_moi_truong.cmd`.

## 0.1.2 (19/12/2026)
UTF-8 file I/O everywhere; clean exit codes for scripts that use bpy in the same process.

## 0.1.1 (19/12/2026)
Fixes from the SlimeModular run. Details: README "Changes in 0.1.1".

## 0.1.0 (17/12/2026)
First version: CLI and MCP, bakes, layer stack, line art and regions, Material Library, web editor, game shader,
web and Unity export, PBR set to hand-painted layers, asset library.
