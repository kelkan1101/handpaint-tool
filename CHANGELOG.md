# HandPaint changelog

Newest first. Every update gets an entry here. Details and examples stay in README.md.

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
