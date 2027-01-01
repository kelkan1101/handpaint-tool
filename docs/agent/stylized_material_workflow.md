# Stylized material workflow (HandPaint)

A guide for an agent (Claude through the MCP server or the `hp` CLI) painting a stylized, hand-painted
material. It follows the way texture artists build stylized materials in Substance 3D Painter, written
for HandPaint's layers. Read it once before you start, then work layer by layer.

## 1. The idea in one paragraph

A stylized material is mostly **value and shape**, painted on purpose, not photo detail. Artists in
Substance Painter build it from fill layers with masks driven by the baked mesh maps (AO, curvature,
position, world normal), so the same stack adapts to any model. They paint the big light-and-dark masses
first, then the material's own breakup, then small accents (rust, moss, dirt), then cavities and edge
highlights, then a gradient pass and hand-drawn lines. High-frequency photo noise is blurred or cut into a
few flat steps. Anything saved as a smart material must only read the bakes, never pictures painted for
one UV layout. HandPaint works the same way.

## 2. Substance Painter -> HandPaint

| Substance Painter | HandPaint |
|---|---|
| Fill layer with a black mask per material (polygon fill) | any layer with `mask: {"material": "<name>"}` |
| Base colour fill | `base_palette` (palette role `base`) or `fill` |
| AO generator for form (dark mass, light mass) | `base_palette` role `shadow` masked by `{"bake":"ao","invert":true,"levels":[0.03,0.55]}`; role `light` masked by `{"bake":"ao","levels":[0.9,1]}`; `contact_shadow` |
| Light generator / baked lighting (stylization filter) | `form_light` (`light_dir`, `bands` 2..4 for painted steps), `color_light` (cel light with a hand line) |
| 3D linear / position gradient | `final_pass` (dark bottom, top gloss, bounce), `form_light.height_dark`, `gradient_map` |
| Mask editor: cavity | `cavity` |
| Mask editor: edges / edge highlight | `edge_highlight` (bake curvature) or generator `edge_highlight_mesh` (the mesh's sharp convex edges, broken strokes) or `edge_line` (thin, unbroken, lit from the colour below) |
| Edge wear / metal edge wear | `wear` (edge, joint, top_bias, cavity, bottom, drip) |
| Rust leaks, grunge, dirt, moss (smart masks) | generators `rust`, `dirt`, `moss` (image layer with `params.recipe`) |
| Material breakup (per stone face, per plank) | generator `face_patches`, `region_fill` after `lineart_generate`, `brush_breakup` |
| Blur + histogram scan to drop photo detail | `bands` in generators and `form_light`, `brush_breakup.levels`, `stylize` |
| Soft border between two materials (moss on rock, grass on wall) | `material_blend` (follows colour changes; two materials needed) |
| Cracks drawn by hand, also traced from a picture | `crack_add` with a crack brush; `camera_solve` first to place them in pixels of the picture |
| Hand-painted fixes and details on a black mask | `paint` layer (`paint_strokes`) |
| Outlines / ink | `lineart`, generator `hand_line` |
| Flat shading per polygon group, chiselled rock | generator `chisel_light` (one tone per face), `chisel_facets`, `chisel_strokes`, `chisel_grooves`; smart material `chisel_rock` |
| Noise or alpha in a mask, Blur Slope, warp, anchor point | mask nodes `noise`, `alpha`, `layer` with `filter` (README, "Mask nodes") |
| Smart material | `smart_save` / `smart_apply` (generated layers are made again from the new model's bakes) |

## 3. Layer order (bottom first)

Keep every step its own named layer so it can be judged and switched off alone.

1. **Base colour** - `base_palette`. Pick the palette first (a FieldKit preset `hp01_*`, `palette_extract`
   from a picture, or `reference_draft`). Values: base in the middle, light about +12 L, shadow about -15 L,
   cavity clearly darker, edge the lightest. Warm lights and cool shadows read as painted.
2. **AO dark mass** - `base_palette` role `shadow`, AO-inverted mask, opacity 0.75-0.9.
3. **AO light mass** - `base_palette` role `light`, AO mask, opacity 0.45-0.7.
4. **Colour drift** - `color_variation` (scale about a third of the object, value 0.05-0.1).
5. **Material breakup** - `face_patches` (stone faces, soft_light 0.6), `brush_breakup` (long vertical strokes
   with `levels` 3-4 for wood grain), or a FieldKit texture through `pbr_import --projection triplanar`.
6. **Form light** - `form_light` from above, `bands` 3 for a painted look.
7. **Accents** - `rust`, `moss`, `dirt` generators. Coverage 0.05-0.3, `bands` 3 for stylized steps.
   Rust lives in hollows, on edges and runs down walls; moss on tops and in hollows; dirt low down.
8. **Cavity** - `cavity`, opacity 0.5-0.7.
9. **Edge highlight** - `edge_highlight` or `edge_highlight_mesh`, the brightest accent of the material.
10. **Wear** - `wear` (chipped lighter edges), stronger on metal and wood.
11. **Gradient pass** - `final_pass` (darker, greyer bottom; small top gloss).
12. **Hand line** - `hand_line` (ink only where it carries form) or `lineart` for joint patterns.

## 4. How to work

- Judge **values first**: render with `render_preview` and also look at it small; if masses do not read at
  game size, fix layers 2, 3, 6 before adding detail.
- Big -> medium -> small. Do not add accents before the masses are right.
- One change at a time, then `render_preview` (or `preview: true` on the edit). Compare with the reference
  if there is one (`reference_compare`).
- Keep stylized colours clean: fewer, flatter steps; avoid photo noise. If something looks dirty, raise
  `bands`/`levels` or lower `color_noise`.
- When the person approves the look, `smart_save` it with a clear name and label so it can go on the next
  model with `smart_apply`.
- If the person teaches a layer order (like the 9-layer method on terrain block M05), follow theirs.

## 5. Shipped stylized smart materials

`stylized_rusty_iron`, `stylized_stone_blocks`, `stylized_mossy_rock`, `stylized_wood_planks`
(see `material_guide` topic `presets`), `terrain_rock_grass_m05`, `terrain_cliff_mossy` and `terrain_rock_bare`. Apply one with `smart_apply`, then
tune palette and layers for the asset rather than starting from an empty stack.
