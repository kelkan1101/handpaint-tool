# Smart material from a reference picture

The person gives a picture of a material (a swatch, a tiling texture, a material ball, a close-up of a
painted asset) and wants the same look on a model. You see the picture; HandPaint measures it and builds a
first stack. You close the gap by eye.

## Steps

1. **Read the guide** `material_guide` topic `workflow` once (layer order and what each layer is for).
2. **Project** - `project_open` (or `project_create` + `bake_maps`). The model must be baked.
3. **Analyze** - `reference_analyze` with `image_path` (and `crop` if the picture has more than one
   material, `size_m` = metres the picture shows across, 1 for a swatch). You get palette roles, value and
   colour drift, grain, ink share, accent groups (rust, moss, dirt, dust, stain with share, patch size in
   metres, specks, streaks) and a sheet picture. Check the sheet: if an accent is really lighting or a
   second material, crop the picture or ignore it.
4. **Draft** - `reference_draft` with `material` (the model's material to paint) and `replace: true` to
   start that material over. It writes the palette, colour drift, fine detail, form light, cavity, edge and
   one `rust` / `moss` / `dirt` layer per accent, then fits the palette so the evaluated texture matches the
   picture's tones. One undo step (`history_undo` takes it back).
5. **Compare** - `reference_compare` (`preview: true` adds a render). Score 0-100 plus hints naming the
   layer and parameter to change. Read the hints, but trust your eyes for shapes: cracks, joints, planks,
   strokes and ink lines are not measured.
6. **Fix** with `layer_update` / `layer_add` / `palette_set` / `pattern_set` + `lineart_generate`, one change
   at a time, compare again. Typical fixes:
   - ink lines in the picture -> `lineart_generate`, joint pattern (`pattern_set` flagstone / ashlar), a
     `lineart` layer, or the `hand_line` generator;
   - wood or bark grain -> `brush_breakup` long vertical strokes, or `pbr_import` of a FieldKit `hp01_wood_*`
     texture with `projection: triplanar`;
   - accent too small or too big -> its layer's `recipe.coverage`; shapes too fine -> `recipe.patch`;
     need drips -> `recipe.streaks`; stylized steps -> `recipe.bands` 3;
   - flat look -> `form_light.bands` 3, `base_palette` AO masses (see the workflow guide).
7. **Save** - when it is right (and the person agrees), `smart_save` with `as_name` and a label in the
   person's language. It can then go on other models with `smart_apply`.

## Limits to tell the person

- A photo carries its own lighting; the draft takes the picture's middle tones as the material colour and
  lets HandPaint's light layers make the shading, so very dramatic lighting in a picture comes out softer.
- Shapes are matched by the generators' settings, not copied: a crack or a logo in the picture is not
  traced onto the model.
- Nothing here calls an AI service or needs an API key: the agent that drives the MCP server (Claude
  Desktop, Claude Code) is the one that looks at the pictures.
