# Stylized smart materials shipped with HandPaint

Each one has a single slot `main` (it goes on the first material of the set, or use `map`). Built by
`tools/make_stylized_presets.py` (the `stylized_*` ones) on the example `sample_block` following
`stylized_material_workflow.md`; run that script again after changing one of them. The `terrain_*` ones come from
approved terrain blocks; edit their `smart.json`. Generated layers are made again from the target model's
bakes, so they fit any baked model. `scale: auto` resizes patches and lines by model size.

| name | label | what it is | layers |
|---|---|---|---|
| `stylized_rusty_iron` | Sắt gỉ stylized | dark painted metal, bright edges, chipped edges, rust in hollows and running down (rust generator on the FieldKit rust mask, 3 steps), dirt at the foot | 12 |
| `stylized_stone_blocks` | Đá khối stylized | warm limestone, each rock face its own shade, AO masses, cream rim on convex mesh edges, hand line, a little moss on tops | 13 |
| `stylized_mossy_rock` | Đá rêu stylized | warm grey rock, moss on tops and in hollows, dirt at the foot, face shading, light rim, hand line | 12 |
| `stylized_wood_planks` | Gỗ stylized | warm oak, grain from long vertical painted strokes, 3-step form light, dark gaps, light edges, chips, dirt | 11 |
| `terrain_cliff_mossy` | Vách địa hình có rêu | warm brown cliff, dark foot and light top, thin cracks, highlights lit from the stone under them, colour-only moss on faces turned up | 16 |
| `terrain_rock_bare` | Đá địa hình trơn | grey brown rock without moss, large flat brush patches, same cracks and highlights | 16 |
| `terrain_rock_grass_m05` | Khối đá + cỏ địa hình (M05) | F's approved 9-layer terrain method, 2 slots (rock, grass) | 12 |
| `std_rock`, `std_rock_grass`, `std_wall`, `std_roof_tile`, `std_wood` | Chuẩn · ... | the standard library: one shared order of ten layer groups driven by the bakes, see README "Standard library" | 13-16 |

Start with the `std_*` one of the right kind when the model has a high poly. On a set with several materials pass
`to: ["Roof"]` so the other materials keep their layers.

Typical use:

```
smart_apply {"name": "stylized_rusty_iron", "preview": true}
palette_tint {"material": "<mat>", "color": "#..."}        # other colour, same shading
layer_update {"layer_id": "<rust layer>", "params": {"recipe": {"gen": "rust", "material": "<mat>", "coverage": 0.25}}}
```

The FieldKit 01 palettes (`material_list`, names `hp01_*`) and textures (`assets_list`) can replace a
preset's palette (`material_apply`) or add a texture breakup (`pbr_import` with `projection: triplanar`).
