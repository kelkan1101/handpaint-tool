# HandPaint 0.2.0 (20/12/2026)

New: comic ink bake, two static maps.

- `hp ink bake P.hpp` writes, in `P.hpp/ink/<set>/`:
  - `ink_lines.png`: ink lines only, black on white, no grey;
  - `ink_lines_alpha.png`: the same ink as black with alpha, to lay over another texture;
  - `gray.png`: grey only, no ink (default: grey of the painted colours with the stack's lineart layers off);
  - `ink.json`: settings and numbers; `preview_ink.png` with `--preview`.
- Ink comes from Freestyle line art rendered from 108 cameras all around the model (36 per ring at 15/40/65 degrees),
  projected back into UV with an occlusion test, weighted by how squarely each view faces the texel, and kept only where
  at least 40% of the views that saw a texel drew a line there (`--keep`). It reads right from any side.
- Options: `--views`, `--elevations`, `--keep`, `--width` (texels of the map), `--crease`, `--res auto`, `--size`,
  `--gray albedo|tone|mix`, `--levels`, `--light`, `--out`, `--preview`, `--keep-views`.
- MCP: new tool `ink_bake` (same options; `preview: true` returns a picture).
- New files: `handpaint/ink.py`, `tests/test_ink.py`; `blender_ops.render_ink_views`, `ink_mesh_arrays`, `ink_view_dirs`.
- Version 0.1.0 -> 0.2.0. No existing command changed; the layer stack is never touched by `ink bake`.
