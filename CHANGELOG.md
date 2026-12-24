# HandPaint changelog

Newest first. Every update gets an entry here. Details and examples stay in README.md.

## 0.1.9 (not released) - fixes from the 0.1.7 review

Built on 0.1.7. 0.1.8 is the material border and crack update on its own branch.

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

Trial, off by default
- AO that stays dark in crevices, for a project with a high poly. In `project.json`, `bake`: `"ao_mode": "even"` (equal share
  of open directions around the true normal) and `"projection": "nearest"` (each texel reads the high surface next to it
  instead of one fixed 2 cm ray distance; all maps gain from it). Optional `"ao_contact"` 0 to 1 darkens contact lines.
  A bake takes about twice as long.
- Pieces laid over each other, like roof tiles, read the piece on top; the first trial left black specks there.

Tests: `tests/test_bug_fixes.py` (7 tests), `tests/light_restore.mjs` (needs node, skipped without it).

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
