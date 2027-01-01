# HandPaint

Small hand-painted texturing tool driven by a CLI (`hp`) and, from step 5, an MCP server.
Spec: "Spec đầu vào: công cụ vẽ handpaint có CLI và MCP" (Claude Doc).

## Setup (once per machine)

Step-by-step for Claude Code on your own computer, including MCP: `SETUP_CLAUDE.md`.

Needs Python 3.11 (Blender 4.2 as a Python module only supports 3.11). About 400 MB.

- **Windows:** run `setup.cmd` (double-click). Then double-click `Mo HandPaint.cmd` to open the editor, or use `hp.cmd ...` in a terminal.
- **Linux, macOS:** `bash setup.sh`, then `bash open_editor.sh`, or `bash hp ...`.

Everything installs into **one shared environment outside the HandPaint folder**, so a new HandPaint version never downloads Blender again:

- Windows: `%LOCALAPPDATA%\HandPaint\venv-py311-bpy42`
- Linux, macOS: `~/.local/share/handpaint/venv-py311-bpy42` (or `$XDG_DATA_HOME/handpaint/...`)

To install a new version: unzip it anywhere and run `setup.cmd` (or `setup.sh`) again. It checks the shared environment and installs only what is missing, which is usually nothing. The first time, it looks for the `.venv` of an older HandPaint folder (next to this one, in Downloads, Desktop, Documents) and moves it to the shared place instead of downloading. `kiem_tra_moi_truong.cmd` or `hp doctor` checks the environment without changing anything (Python 3.11, bpy 4.2.0, numpy, Pillow, scipy, jsonschema, and that Blender loads).

`HP_VENV` moves the shared environment elsewhere; `HP_PYTHON` points the launcher at another Python. A `.venv` inside the HandPaint folder (older versions) still works when there is no shared one.
On a noexec mount call the launcher as `bash hp ...`.

## Import a mesh (OBJ, FBX, glTF)

In the editor, press **Mở / Nhập mesh**:

- pick the lowpoly with UVs (for OBJ, pick the `.mtl` at the same time so material names stay), an optional highpoly for the normal bake, a name and a texture size, then **Nhập và bake**. It bakes the maps, makes ink lines, sets up the basic layers and opens the painted asset (about 30 s to 2 min);
- or press **Dùng mẫu này** on a sample mesh from `examples/meshes/`;
- or open a project you already have.

Imported projects go to `~/HandPaint` (`%USERPROFILE%\HandPaint` on Windows; change with `--workspace` or `HP_WORKSPACE`).

The same from a terminal or an agent:

    hp new examples/meshes/stone_wall_block_low.obj --high examples/meshes/stone_wall_block_high.obj --ready

`--ready` bakes, generates ink lines, adds the `basic` layers and evaluates; without it `hp new` only makes the project.
The lowpoly needs a UV map (UV0, no overlaps); without one `hp new` stops with `no_uv`.

Sample meshes in `examples/meshes/`: `stone_wall_block_low.obj` + `_high.obj`, `ruin_pillar_low.obj`, `sample_block_low.obj` (each with its `.mtl`).

## Step 1 commands

    bash hp new  mesh.glb [--high high.glb] [--size 1024] [--out X.hpp]   # import, weld, check UVs
    bash hp info  X.hpp
    bash hp check X.hpp                    # overlap, padding, out of 0..1, density, topology
    bash hp bake  X.hpp [--maps ao,curvature] [--samples 16] [--bevel 0.03]
    bash hp bake import X.hpp --map ao --file my_ao.png
    bash hp render X.hpp --bakes [--camera iso_game,three_quarter]   # contact sheet PNG
    bash hp validate X.hpp

Every command prints one JSON object on stdout (errors: `{"ok": false, "error": code, ...}`,
exit code 2); progress goes to stderr.

## Step 2 commands (layer stack)

    bash hp stack init X.hpp [--preset basic|empty]      # base_palette, form_light, cavity, edge_highlight
    bash hp layer list X.hpp
    bash hp layer add X.hpp --type fill --params '{"color":"#aa7744"}' --mask '{"material":"M_Floor"}'
    bash hp layer update X.hpp L4 --params '{"threshold":0.3}' --opacity 0.6
    bash hp layer move X.hpp L4 --to 1          # 0 = bottom
    bash hp layer remove X.hpp L4
    bash hp mask set X.hpp L3 --mask '{"op":"multiply","inputs":[{"material":"M_Wall"},{"bake":"ao","invert":true}]}'
    bash hp palette get X.hpp
    bash hp palette set X.hpp --material M_Wall --role base --color "#c8a173"
    bash hp history X.hpp ;  bash hp undo X.hpp
    bash hp evaluate X.hpp                      # cache/<set>/albedo.png, about 1 s at 1024
    bash hp render X.hpp --steps --game [--camera iso_game,three_quarter]

Layer types: fill, base_palette, form_light, cavity, edge_highlight. Blends: normal, multiply,
screen, overlay, soft_light, add, color. Mask sources: bake (ao, curvature, convex, concave,
thickness, height, pos_x, pos_y, up) with levels/gamma/invert, material, value, and op
(multiply, add, subtract, max, min) over inputs. Palette roles: base, light, shadow, edge,
cavity, ink, wear (per material).

## Notes

- Bake maps are linear PNG (16-bit for curvature, normal_os, position, normal_ts).
- Without a highpoly, edges come from the Cycles Bevel node (`bevel_radius`, default 1.2 % of
  the bounding-box diagonal). AO-based maps are baked at low sample counts and smoothed inside
  the UV islands (`smooth_px`).
- Test asset: `assets/make_stone_wall_block.py` -> `assets/out/stone_wall_block.glb`;
  baked example in `examples/stone_wall_block.hpp`.

## Step 3: line art and regions

```
bash hp lineart generate P.hpp [--angle 30]      # ink strokes from hard edges, material borders, open edges
bash hp lineart list P.hpp [--kind open_edge]
bash hp lineart edit P.hpp --stroke E14,E41 --enabled false   # or --width 1.5
bash hp pattern get P.hpp
bash hp pattern set P.hpp --material M_Floor --type flagstone --params '{"cell":0.3}'
bash hp region list P.hpp [--material M_Wall] [--limit 20]
bash hp inspect P.hpp --pos=0.3,-0.3,0.22        # or --uv=0.4,0.2 ; use = when a value starts with -
bash hp region update P.hpp R600000e5a8bb6f --color "#7aa0b8"   # or --role shadow, --merge-into Rxxx, --clear
bash hp render P.hpp --steps --regions --game --camera iso_game,front
```

- `stack init` (basic) now gives 6 layers: base_palette, region_fill, form_light, cavity, edge_highlight, lineart.
- Patterns: `ashlar` (coursed blocks, flagstone caps on top faces) and `flagstone` (jittered Voronoi; sides get vertical joints). `none` makes one region per face group.
- Region ids stay the same while the mesh and pattern settings stay the same, so overrides survive a re-evaluate.
- form_light now lights the colours below it (`keep_colors`), so region colours survive.
- Region and stroke edits are not in `hp undo` yet; take them back with `region update --clear` or `lineart edit --enabled true`.
- Camera-dependent silhouette outlines belong to the shader (step 8).

## Step 4: more generators and style knobs

```
bash hp style get P.hpp
bash hp style set P.hpp light_dark=0.7 edge_emphasis=0.8      # knobs 0..1, 0.5 = layer params as written
bash hp style set P.hpp --preset dam_cu warmth=0.6            # start from a preset in styles/
bash hp style save-preset P.hpp my_look --note "..."
```

- New layer types: `color_variation` (3D noise drift of hue, saturation, value), `contact_shadow` (broad AO darkening, stronger on floors and in joints), `wear` (noise-broken patches on convex edges and stone joints), `brush_breakup` (streaky brush value change along each face plus dabs). `cavity` and `edge_highlight` gained `breakup`.
- `stack init` (basic) now gives 10 layers: base_palette, region_fill, color_variation, form_light, contact_shadow, cavity, edge_highlight, wear, brush_breakup, lineart.
- Knobs: light_dark, edge_emphasis, cleanliness, detail_density, warmth. The mapping from knobs to layer params is `KNOB_MAP` in handpaint/style.py. detail_density also scales stone sizes, which changes region ids.
- Noise runs on baked 3D positions, so it has no UV seams. Evaluate with 10 layers at 1024: about 5 s.

## Step 5: full CLI and MCP server

New commands:

```
bash hp status P.hpp                                  # sets, bakes, layers, ink, regions, style, lock, problems
bash hp preview P.hpp --camera iso_game,back --light game --channel final --size 512 [--with-uv]
     # channel: final, upto:<layer>, solo:<layer>, regions, ink, bake:<map>; --overlay regions|ink
bash hp inspect P.hpp --screen 192,250 --camera iso_game --res 384 --layers   # pick a pixel on a preview
bash hp paint P.hpp --strokes '[{"space":"screen","camera":"iso_game","res":384,
     "points":[[110,235],[220,262]],"radius":8,"color":"#7a8443","opacity":0.7}]' [--layer L12] [--clear]
bash hp undo P.hpp --steps 3
bash hp request-lock P.hpp --note "ready"             # agents ask; only a person locks
bash hp lock P.hpp / bash hp unlock P.hpp             # a person types the project name
bash hp mcp [--project P.hpp]                         # MCP server on stdio
```

- `stack init` (basic) now gives 11 layers: the ink is split into `ink pattern` (stone joints) and
  `ink form` (hard edges, material borders, open edges), so each has its own opacity and width.
- Layer type `paint`: strokes in `pos` (metres), `uv` or `screen` space (pixels on a preview,
  turned into points on the mesh when added). Colour, palette role or erase; opacity, hardness, jitter.
- Screen picking uses the camera matrices (cached in `cache/cameras_<res>.json`) and the baked
  position map, so it needs no extra render.

MCP: 29 tools (project, bake, stack, layers, masks, palette, line art, patterns, regions, paint,
style, evaluate, render_preview, inspect_point, history, request_lock), resources
`hp://project/status`, `hp://project/stack/<set>`, `hp://project/lineart/<set>`. Each tool runs the
same `hp` command in its own process. Edit tools take `preview: true` to return a 384 px picture.
There is no lock or unlock tool. Material library tools come in step 6, export in step 8.

Client config (Claude Code `.mcp.json` or any MCP client):

```json
{"mcpServers": {"handpaint": {"command": "bash",
  "args": ["/mnt/project-files/handpaint-tool/hp", "mcp"]}}}
```

Test run: `examples/mcp_run/` holds the log and pictures of an agent building
`examples/ruin_pillar.hpp` from `assets/out/ruin_pillar.glb` through MCP only
(`tests/mcp_client.py` is the small client used).

## Step 6: Material Library and palette extract

The library is shared by all projects, in `/mnt/project-files/handpaint-lib/materials/` (move it with `HP_LIB`).
It starts with 7 materials: `stone`, `brick`, `wood`, `roof_tile`, `cloth`, `metal`, `foliage`.
Each entry holds a 7-role palette, a joint pattern, and layer settings for that material only
(stored on each layer as `material_params`, so other materials of the set keep theirs).

```
hp material list [--group wood]
hp material show wood
hp material apply wood P.hpp --material M_Door        # one undo step; also sets the joints
hp material save-from P.hpp --material M_Stone --as my_stone [--group stone] [--force]
hp palette extract ref.png [--crop x0,y0,x1,y1] [--out swatch.png]
                   [--project P.hpp --material M_Stone] [--save-as name --group stone]
```

New joint patterns: `bricks`, `planks`, `shingles`, `panels`, `clumps` (besides `ashlar`, `flagstone`).
`palette extract` drops a flat background, groups colours in Lab, takes the biggest colour family as the
material (lit side = base, since references are painted with light already) and returns other hues
(moss on stone) as `accents`. `save-from` stores layer settings changed from the defaults plus that
material's own settings; paint strokes stay with the mesh.

MCP adds 5 tools (34 in all): `material_list`, `material_show`, `material_apply`, `material_save`,
`palette_extract`. Review sheets: `examples/material_library_step6.png`, `examples/palette_extract_step6.png`.
The sample mesh is `assets/make_sample_block.py` → `examples/sample_block.hpp`.

Known limits: roof tiles are flat rows (no curved tile or overlap shape yet, that needs mesh or the
step 8 shader); metal rust shows along every edge; the extracted shadow colour follows the reference's
painted shade, so it can read greyer than the stack's own shading.

## Step 7: web editor and lock

```
bash hp serve [examples/stone_wall_block.hpp]            # then open http://127.0.0.1:8765
bash hp texture P --channel final|regions|ink|upto:L5|solo:L4|bake:ao --out x.png
bash hp lock P --note "bản giao game"                  # asks you to type the project name
bash hp unlock P
/opt/hp-venv/bin/python tools/build_demo.py examples/stone_wall_block.hpp demo_site   # static demo page
```

- The page shows the asset in 3D (flat or game light, fixed game camera) and has tabs for layers, palette colours,
  regions and ink, style knobs, the material library and history. Tools: orbit, pick region (Shift adds),
  edit ink strokes, brush (paints into a "tô tay" layer). Ctrl+Z undoes.
- Every edit on the page runs the same `hp` command an agent would run, so it lands in history and undo works for it.
  Region colours, ink edits, pattern and style changes now also go into history.
- Changes made by an agent or in a terminal show up on the page within about 2 seconds, with a note saying so.
- Lock is a person's step: the page asks for the project name to be typed, `hp lock` needs a terminal, and MCP has
  no lock tool (agents can only call `request_lock`, which shows a banner on the page). Lock writes `locks/NNN/`
  and `export/<name>_<set>_albedo.png`; while locked every write answers `locked`.
- The server listens on 127.0.0.1 only and every write needs the per-run token that is written into the page.
- `demo_site/` is a copy of the page with the stone wall data built in. With no server it can recolour regions,
  undo that and try the lock; other edits say they need `hp serve`.

## Step 8: game shader, web and Unity export

The look in the game = the painted albedo (light and shade already painted in) + a tinted cast shadow + a dark outline around the silhouette that follows the camera. The same maths runs in three.js, in Unity (URP) and in the Blender preview.

```
bash hp shader get P                     # current settings and help
bash hp shader set P outline_width=3 shadow_strength=0.8 shadow_tint=#5a4a6e
bash hp preview P --light game --size 768 --out /tmp/game.png
bash hp export web P [--out DIR]         # .glb + albedo PNGs + .handpaint.json + hp_material.js
bash hp unity link P --unity "D:/MyGame" --id market_stall   # once: this project -> that Unity project, that asset id
bash hp export unity P --target market_stall                 # every later export: straight into Assets/, in place
bash hp export unity P [--out DIR] [--no-zip]                # or a plain folder + zip, as before
bash hp palette tint P --material M_Roof --color '#3d6fa8'   # recolour a whole material palette from one colour
```

Settings: `shadow_tint`, `shadow_strength`, `exposure`, `ambient_tint`, `outline_color`, `outline_width` (pixels at 1080p), `outline_opacity`. `shader set` is undoable and blocked while the project is locked. MCP tools: `shader_get`, `shader_set`, `export_web`, `export_unity`. The editor has a "Shader game" tab with the same settings.

A locked project exports the lock snapshot; an unlocked one exports a fresh evaluation and the manifest says `"state": "draft"`.

### three.js

```js
import { loadHandpaintAsset, setupShadowLight } from './hp_material.js';
const asset = await loadHandpaintAsset('export/web/stone_wall_block.handpaint.json');
scene.add(asset.scene);
setupShadowLight(sun, asset.scene);   // renderer.shadowMap.enabled = true
```

To show it under the light of a Unity scene: `setGameLight(THREE, asset.scene, { light_color: '#ff9a4d', light_intensity: 1.2, ambient_color: '#404a70' })`. The three.js light gives the direction and the shadows only. Without this call the light is neutral and the picture is the paint. In the editor: "Shader game" tab, "Thử đèn như trong Unity" (for looking only, not saved).

### Unity (URP 17, Unity 6)

**Export straight into a Unity project, again and again (recommended).**

1. Link once: `hp unity link P --unity <Unity project folder> --id <asset id>` (or the "Xuất vào Unity" box in the editor's export tab). The folder must have `Assets/` and `ProjectSettings/ProjectVersion.txt`. The link is stored in the HandPaint project, so the target never depends on which project another editor tab opened last; the editor also refuses edits from a tab whose project is no longer the open one.
2. Export: `hp export unity P --target <asset id>`. It writes `Assets/HandPaint/Assets/<id>/` (`<id>.fbx`, `<id>_<set>_albedo.png`, `<id>.handpaint.json`) plus the shader and editor script.
3. Re-export as often as you like. Files keep their names, and their `.meta` files (so their GUIDs) are never touched; files whose content did not change are not written at all; the FBX is reused byte for byte while the mesh is the same. Changing a colour rewrites only the albedo PNG (and the manifest). The result lists `added`, `updated`, `unchanged`, `removed`.
4. Everything is built and checked in `<Unity>/Temp/hp_<id>_*` first (PNG readable, FBX valid). If anything fails, the Unity project is left exactly as it was.
5. The asset folder remembers which HandPaint project wrote it; another project gets `target_taken` unless `--force`.

**In Unity**, `HandPaintPostprocessor.cs` sets up each asset when its manifest changes:
- one material per source material, `<id>_<source>.mat`, whatever the light mode, so nothing is duplicated;
- a value you changed by hand on that material in Unity is kept (the script remembers what it last wrote and only rewrites values you have not touched; the Console lists what it kept). `Tools/HandPaint/Reset Selected Materials To Export` hands them back to the export;
- the prefab `<id>.prefab` is made once and never rebuilt, so scene objects and overrides stay;
- a missing texture never blanks a material;
- the texture's wrap mode comes from the export, per axis: Repeat when the UVs of the set go outside 0..1, or when the texture is a sheet of strips that runs from border to border and goes on across it (wood, plaster, roof strips); Clamp otherwise. `hp export unity` prints it under `wrap`. A wrap mode you set by hand in the Inspector is kept.

**Colour check:** `Tools/HandPaint/View/Unlit (colour check)` shows every HandPaint material as the bare albedo (no light, shadow or outline), to tell texture import problems from shader problems. `Tools/HandPaint/View/Shaded (cel + outline)` turns the shader back on. `Tools/HandPaint/Check Colour Setup` reports colour space, sRGB, max size and compression of the albedo textures.

**Old way (a folder and a zip):** `hp export unity P --out DIR` and unzip `<name>_unity.zip` into the Unity project root. Menu `Tools/HandPaint/Set Up All Assets` redoes the set-up for every asset.

Note: projects exported before this version used material names per light mode; start in a Unity project without that old export.

**Scene light:** a white main light of intensity 1 with ambient colour 0.5, 0.5, 0.55 shows the exact paint. Away from that the dark step follows the ambient colour, the part above it follows the main light's colour and intensity, and extra lights add to it. `Light response` and `Ambient response` at 0 on a material turn that off; `Cull` = Off draws thin sheets from both sides. These four values are set in Unity, the export does not write them.

**Vertex colour and normal map (0.1.13).** Two switches on each `HandPaint/Painted` material, both off by default and never written by the export:
- `Multiply vertex colour`: `On` for a mesh that carries paint in its vertex colours, like stepping stones that share one light texture. The values are read as sRGB, as Blender writes them into an FBX; `OnLinearValues` takes them as they are. Leave it off where the vertex colours are masks (wind, blending), or the model gets odd tints.
- `Use normal map`, with `Normal map` and `Normal map strength`: a tangent space map, OpenGL style (Y up). In cel mode the light steps follow it. In baked mode the paint gets lighter or darker where the map leans towards or away from the main light, never darker than the shadow tint; in a cast shadow and on faces turned away nothing changes. A flat map changes nothing.

A normal map kept under `Assets/HandPaint` needs a name that ends in `_normal`, `_NormalGL`, `_nrm`, `_nor` or `_N`, or its Texture Type set to Normal map; every other picture there is imported as a colour texture. `hp_material.js` has the same two (`MESH_DATA`, last argument of `applyHandpaint`).

Shadow softness and distance come from the URP asset, not from the material. The Unity shader and script were not compiled here (no Unity in this environment); the export side was tested against a fake Unity project folder (`tests/test_unity_export.py`).

## Looks (ready-made art directions)

A look sets style knobs, layer settings, palette and the game shader in one step. `hp undo` takes it back, and re-applying a look never stacks colours (the palette starts from the one before the first look).

```
hp look list
hp look show anime_tuoi
hp look apply examples/stone_wall_block.hpp anime_tuoi
hp look apply P anime_tuoi --only display      # game light and outline only; the painted texture stays as it is
hp evaluate examples/stone_wall_block.hpp
```

| look | what it gives |
|---|---|
| `anime_tuoi` | Bright anime: clean saturated colours, 3-step cel light, cool violet shadows, thin ink, little dirt |
| `anime_mem` | Soft pastel: light colours, smooth light with no steps, very light ink |
| `anime_chieu` | Warm evening sun: rich colours, sharp 2-step light, strong violet shadows, clearer outline |

MCP: `look_list`, `look_apply`. Web editor: Style tab, "Look có sẵn". Looks live in `looks/*.json`; copy one to make your own.

Default look: every new asset made with `hp new --ready` (also the web editor's Open / Import mesh and MCP `project_create` with `ready`) starts with `default_look` from `settings.json`, now `anime_tuoi`. Use `hp new mesh.obj --ready --look none` for one asset without a look, or set `"default_look": "none"` to turn it off.

## Hand-drawn silhouette outline

The game-shader outline can vary in thickness like a brush line instead of an even width:

```
hp shader set examples/stone_wall_block.hpp outline_jitter=0.6 outline_jitter_scale=0.3
```

- `outline_jitter` 0..1: 0 is an even line, 1 is strong thick-thin with tapering ends.
- `outline_jitter_scale` (m): length of one thick-thin swing on the model. Smaller gives a busier line.

The width comes from a 3D noise on the model, so it stays put on the object when the camera moves. three.js splits long edges so the width changes along them. In Unity the width changes per vertex only, so a long edge with no vertices in the middle tapers between its ends instead of wobbling.
Web editor: Shader tab, "Độ rung nét viền" and "Cỡ nhịp dày mỏng".

See `examples/anime_looks_stone_wall.png` and `examples/outline_hand_drawn_compare.png`.

## Brushes and alpha carving

Strokes can use an alpha tip (a grey picture stamped along the line) or a named preset.
Tips live in `brushes/tips/*.png` (and `<project>/brushes/tips/` for tips that travel with a project);
presets in `brushes/presets.json`. See `examples/bo_dau_co.png`.

```
hp brush list [project]                      # presets and tips
hp paint P --strokes '{"space":"pos","points":[[x,y,z],...],"radius":0.03,"brush":"vet_nut","color":"#3a2a20"}'
hp paint P --brush reu --strokes '[...]'     # default preset for strokes that name none
hp brush import crack.png --name "Vết nứt to" --preset [--invert] [--project P]
```

Stroke fields beyond the old ones: `brush`, `tip`, `spacing` (0.02–2, × diameter), `flow`, `angle`,
`angle_jitter`, `size_jitter`, `scatter`, `follow` (turn the tip along the stroke), `seed`.
Strokes are stamped on the 3D surface (tangent frame from the baked normals), so they wrap edges.

Three more: `tips` (a list; each dab takes one picture by lot, never the same twice running), `flip` (mirror about half of the
dabs) and `lay`: `"flat"` lays the picture whole on the face under the dab, so it runs on over a bevel and stands upright on a
wall; the default `"wrap"` bends with every face. A stroke's own `tip` wins over the `tips` of its brush.

### Grass brushes (0.1.16)

For grass painted as masses, not blade by blade. Pictures: `assets/alphas/grass_*`, `clover_*` and `leaf_*`, two per piece: `_shape` (silhouette, solid)
and `_shade` (light and dark clumps inside it). `tools/import_grass_brushes.py` cuts them from F's separated pictures.

| brush | label | use |
|---|---|---|
| `co_mang` | Cỏ mảng | the mass, in the dark green |
| `co_mang_sang` | Cỏ mảng, lớp sáng | the same points, radius and `seed` in a lighter green: the light lands on its own mass |
| `co_nhanh_le` | Nhánh cỏ lẻ | a few light sprigs on top, small |
| `co_cum_dai` | Cụm cỏ dài | long blades, six tufts together |
| `co_bui` | Bụi cỏ đứng | one of three single tufts |
| `co_ba_la` | Mảng cỏ ba lá | clover |
| `co_bui_ba_la` | Bụi cỏ có ba lá | a tuft with clover and sprigs |
| `bui_la_hoa` | Bụi lá và hoa | broad leaves and flowers |
| `rai_co_ba_la`, `rai_la_nhon` | Rải cỏ ba lá, Rải lá nhọn | a whole scatter in one dab, seen from above |
| `la_ba_la_le`, `bui_la_nhon_le` | Lá cỏ ba lá rời, Bụi lá nhọn rời | single leaves or tufts seen from above, turned and sized by lot |

All but the first three are accents with every leaf drawn: one or two on a mass are enough. The five from `co_cum_dai` to
`bui_la_hoa` are drawn from the side, root at the bottom, so they stand upright on a wall and point to +Y on a top. They paint the lights only; on bare stone first lay the same dab in
dark green with the picture's `_shape` (`"tip": "grass_tuft_03_shape"`).

Paint clump by clump from back to front (dark, then light, then the next clump), each clump a slightly different light green;
then the front ones stand out from those behind. To melt the border into the stone, first lay a soft
wash (`mem`, a little wider than the clump) and the clump's own `co_mang_sang` 15% larger, both in a colour between grass and
stone at 50 to 60% opacity. Or go along the finished border with the soft rim brush:

### Soft grass rim (0.1.17)

`co_vien_mem` (Viền cỏ mềm) melts a hard grass border into the stone. Drag it once along the border, half on the grass and half on the
stone, on a paint layer above the grass. Thin soft clumps lie along the stroke, the stone shows through and the width varies by itself.

- Radius: about half the clumps of the grass, 0.07 to 0.13 m on a top 1.5 m wide.
- Colour: the light green of the grass next to the border (key P picks it). A green mixed with the stone's colour looks milky.
- Too thin or too thick: `flow` (0.50). Going over the same place twice makes it thicker.
- Blades still cut out sharply: first erase with the same brush on the grass layer, radius 25% smaller and a little outside the
  border, then paint the rim.
- It may run a little over the top edge; the picture does not break at the bevel.

Pictures: `assets/alphas/grass_rim_01` to `07`, `_shade` (thin, the brush uses these) and `_shape` (the same clumps, dense: as a `tip` at
30 to 40% opacity to close gaps). `tools/import_grass_rim.py` cuts them from the same picture as `co_mang`.

### Rock sheets (0.1.18)

F's seven rock sheets, each split in three: `_khe` (the dark gaps) and `_sang` (the light lines) are brushes, `_xam` (the whole sheet round
middle grey) is a picture for the `chisel_stamp` layer. Pictures `assets/alphas/van_da_*`; `tools/import_rock_sheets.py` cuts them.

| sheet | label | use |
|---|---|---|
| `van_da_mang_lon` | Mảng lớn | the main sheet |
| `van_da_nut_cheo` | Nứt chéo lớn | the main crack, once per large face |
| `van_da_mat_vat_canh` | Mặt vát cạnh | bevel light round a face: size it to the face, its chips belong at the rim |
| `van_da_mang_nut` | Mảng nứt | lightly only, scaled up |
| `van_da_nut_day` | Nứt dày | lightly only, with care |
| `van_da_lop_1_bac`, `van_da_lop_nhieu_bac` | Lớp 1 bậc, Lớp nhiều bậc | layered steps: sparingly, on a few large faces |

- **Gaps and light in one go, in line with each other:** layer 07c of `chisel_rock` (or any `chisel_stamp` layer), `picture` =
  `van_da_nut_cheo_xam` and so on ("Ảnh" in the web editor). Grey 128 leaves the stone as it is, darker and lighter parts shade it in its own
  colour. `amount` = strength, 0.3 is light. 07c lays a sheet large and somewhat off the middle of the face. The three sheets with a bevelled
  frame (`mat_vat_canh`, `lop_1_bac`, `lop_nhieu_bac`) belong in 07b, which sets them in the middle: `size` as large as the face, `amount`
  about 0.5, `turn` 0, `count` 1.
- **By hand:** brushes `van_da_*_khe` in a dark stone colour (not black), one click per place, radius up to 40 cm in the editor and any size
  from the command line. `van_da_*_sang` in a light stone colour over it, thin. Two clicks with the mouse never land on quite the same spot; for
  both parts in line use the layer, or two strokes with the same `points`.
- An `_xam` picture is no brush: as a `tip` it paints a grey square. In other programs lay it over the stone as Overlay or Soft Light.
- The sheets do not tile. Their outermost 3 to 6% fade out, so a dab has no straight border. The brushes of the two layered sheets also leave out the
  sheet's bevelled frame (`hardness` 0.7; set it to 1 to have the frame).

Carving: `hp paint P --carve L10 --strokes '[...]'` cuts holes in any layer's alpha (default erase);
add `"restore": true` to a stroke to paint it back, `--clear` to drop all cuts. Undo works.
Web editor: Vẽ tay tool, mode Vẽ / Tẩy / Khoét / Trả lại, preset list with tip preview, "+ Đầu cọ" imports a picture.
See `examples/bo_co_va_khoet_alpha.png`.

Extra stroke options (from the hand-painted workflow): `"brush": "vuong"` is a flat square tip for blocky strokes; `"pressure": [..]` gives pen pressure 0..1 per point, which scales flow along a tip stroke; `"mirror": "x"|"y"|"z"` also paints the stroke mirrored across the model's middle. In the editor: **Đối xứng** picks the mirror axis, **Lực bút** uses a stylus's pressure, and **Hút màu** (key P) takes the colour under the next click.

## Soft border between two materials

Layer type `material_blend` mixes the colours the layers below have on both sides of a border, by the real distance over
the model. Nothing is saved as a picture: change the moss colour and the border follows.

```
hp layer add P --type material_blend --params '{"a": "M_Rock", "b": "M_Moss"}'
```

- `a` ground, `b` the cover on it (moss, grass, dirt); left out, they are filled in. The set needs two materials.
- `style`: `brush` (ragged like brush hairs, default), `fade` (even), `steps` (flat steps, for cel art).
- `width_a`, `width_b` metres it reaches into each side, `ragged`, `spots` (loose dabs near the border), `strength`,
  `meet` (how much of `b` right at the contact). Sizes are multiplied by `size_scale`, set from the model's size.
- It goes under ink, cracks and hand strokes unless `--index` says otherwise. Two materials of nearly the same colour
  change very little. A set whose moss is only a mask on one material has no border to blend; soften that mask instead.

## Cracks

A crack is a line on the model plus a crack brush: how width and darkness run along it, how it kinks, which branches grow
from it. The dark core and the thin light rim come from the colours below, so one brush fits any stone.

```
hp crack brushes                                              # nut_chinh, nut_toc, khia_mep, nut_y, nut_giua
hp crack add P --lines '[{"points": [[x,y,z],...], "brush": "nut_toc"}]' [--level nhat]
hp crack list P | hp crack remove P c1,c4 | hp crack level P nhat     # nhat: 30% fainter, half width
```

The first point is where the crack opens. Brushes are in `brushes/cracks.json`; `<project>/brushes/cracks.json` adds or
changes some for one project. Cracks belong to one mesh, so a smart material leaves drawn lines out; a `crack_lines` layer
with an `auto` recipe (`per_m2`, `length`, `brushes`, `seed`) gets new lines on each model it is applied to.

Over a reference picture: match the model to it once, from 6 or more pairs of a pixel and the same corner on the model
(at different depths, not all on one face), then give points in pixels of that picture.

```
hp camera solve P --image ref.png --pairs '[[px,py,x,y,z],...]' --name anh_mau      # says how far off it is
hp crack add P --camera anh_mau --lines '[{"points": [[px,py],...]}]'
hp preview P --camera anh_mau                                                       # any command that takes a camera
```

Web editor: tool **Vết nứt** draws by dragging, deletes by clicking, and **Khớp ảnh mẫu…** takes the picture and the pairs,
then lays the picture over the model to trace. MCP: `crack_add`, `crack_list`, `crack_remove`, `crack_level`,
`crack_brush_list`, `camera_solve`, `camera_list`.

## Coloured light baked into a layer

`hp layer add P --type color_light --params '{"color":"#ffd9a0","shadow_color":"#6a5a9a","azimuth":35,"elevation":50,"bands":3,"line":true}'`
lights the model with a coloured light computed live (heavy). When it looks right,
`hp light bake P <layer>` writes it into still picture layers (light, shadow and the optional
hand-drawn line on the light/shadow edge) and turns the live layer off, so the game reads only a texture.
Web editor: the layer shows sliders for direction and amount, and "Chốt thành layer ảnh".
See `examples/anh_sang_mau_chot_layer.png`.

## Base colour from a picture

`hp basecolor import P albedo.png [--material M_Stone]` adds an `image` layer under the light and ink layers,
read in the mesh's UVs (RGBA alpha is kept). Looks, regions and cel mode work on top of it.
Web editor: "Nhập base color từ ảnh…" in the Layers panel. See `examples/base_color_tu_anh.png`.

## Dynamic cel mode (optional)

`hp shader set P light_mode=cel cel_bands=2|3 cel_softness=... ` makes the game shader split light into
bands from the real light direction (three.js and Unity). The export then ships a flat albedo with the baked
light left out. The default stays `light_mode=baked`.

## Finishing layers

Five layer types for the last stage of a hand-painted texture. Add them with `hp layer add <project> --type <type>`
(or "Thêm lớp" in the editor); each works on the layers under it.

- `gradient_map`: the brightness of the layers below picks a colour from `stops` (`[[0, "#hex"], ..., [1, "#hex"]]`),
  mixed in OKLab. With `stops: null` each material uses its own palette (cavity, shadow, base, light, edge). Give a
  material its own ramp with `material_params`. `source` can also be a bake (`ao`, `height`, ...). Default opacity 0.6.
- `thickness_glow`: thin parts glow as if lit from behind (`azimuth`, `elevation`, `facing`). `levels: null` picks the
  thinnest part of each asset by itself. Blends with `screen`.
- `slope_blur`: dirt from a mask (creases and outer edges by default, any mask node in `source`) running down the form
  in 3D, stopping at UV seams. `length_px`, `decay`, `noise`, `role`/`color`. About 1.5 s at 1024 px.
- `stylize`: a Kuwahara filter on the layers below: flat patches with crisp edges, like broad strokes (`radius_px`).
  Put it under the ink layers so the lines stay sharp.
- `final_pass`: bounce light from the ground (`bounce_*`), greyer and a bit darker near the ground (`desat_bottom`,
  `dark_bottom`, `fade_height`), a soft highlight on top surfaces (`top_gloss`) and light value noise (`noise_amount`).
  Put it on top of the stack.

Suggested order, bottom to top: ... cavity, `gradient_map`, edge_highlight, wear, `slope_blur`, brush_breakup,
`stylize`, `thickness_glow`, lineart, `final_pass`.

## PBR set to hand-painted layers

A PBR texture set (albedo, AO, height, normal, roughness, metallic) is turned into albedo layers.
Nothing ends up as a normal map: the maps only drive tone layers baked into the colour.

```
hp pbr import project.hpp --dir path/to/Rock_2K-PNG          # UV-mapped set made for this mesh
hp pbr import project.hpp --dir ... --strength 0.8 --keep-base   # keep the tool's own colours, add only the light
hp pbr maps project.hpp                                       # what was imported, and the derived sources
```

It adds layers named "PBR: ..." (cavity shadow from AO, edge light and groove shadow from height or normal,
gloss spots from roughness, metal tint from metallic). Re-import replaces them, never stacks them.
The web editor has a "Nhập bộ PBR..." button in the Layers panel. MCP tools: `pbr_import`, `pbr_maps`.

## Asset library (alphas and texture sets)

The tool ships 16 alpha stamps and 8 tiling texture sets, all made by `tools/make_assets.py` and released as CC0.
Alphas work as brush tips by name; texture sets project onto any mesh, no UVs needed.

```
hp assets list [--kind alpha|texture]
hp assets sheet --out library.png
hp pbr import project.hpp --texture stone_bricks --tile 1.0 --material M_Wall --slot wall
hp pbr import project.hpp --texture stone_cobble --tile 1.4 --material M_Floor --slot floor
```

`--texture` projects from three axes (triplanar) by default; `--tile` is the size of one tile in metres.
Use `--material` and `--slot` to put a different texture on each material; each slot keeps its own layers.

### Adding downloads

Free CC0 sets from ambientCG (ambientcg.com) or Poly Haven (polyhaven.com) work well. Download the PNG zip, then:

```
hp assets add Rock023_2K-PNG.zip --kind texture --license CC0-1.0 --source ambientCG --url <page>
hp assets add my_alpha.png --kind alpha --license CC0-1.0 --name crack_big
```

A licence is required and is kept in `credits.json` next to each item. Only pictures are taken from a zip;
nothing in it is run. Added items go to the user library (`HP_LIB`, or `library/assets` next to the tool).

Every update is listed in CHANGELOG.md.

## Changes in 0.1.1 (19/12)

- `hp new` takes a file with several objects (OBJ, FBX, glTF): they are joined into one mesh, and the result lists their names in `mesh.parts`. Use material IDs to keep module areas apart in the layers.
- A failed `hp new` leaves no folder behind, so the same command can be run again. A folder an older version left half made (HandPaint's empty sub-folders, no `project.json`) is cleared by itself; any other non-empty folder needs `--force`. A real project is never replaced.
- On Windows, the line "Error: Not freed memory blocks ..." that bpy printed at exit is gone. It was a harmless leak report from Blender, not a failure: always go by the exit code and the JSON result.
- A Python error inside a command now ends with a JSON result `{"ok": false, "error": "internal_error"}` (exit 3), with the traceback on stderr.
- `hp --help` names the two-word forms: `hp stack init` = `hp stack-init` (also `bake import`, `mask set`). `stack init` on a set that has a stack needs `--force`.
- Web editor: only answers requests addressed to 127.0.0.1, localhost or ::1 (and a cross-site Origin is refused), so a web page cannot reach it through DNS rebinding. With `--host 0.0.0.0` you chose the network, and any name is accepted.
- MCP: arguments are checked against each tool's schema; a missing, mistyped or unknown argument gives a readable tool error instead of `-32603 KeyError`. Results are compact JSON. `lineart_list` returns 100 strokes per call by default, with `limit`, `offset` and `next_offset` (CLI: `hp lineart list --limit --offset`).

## Changes in 0.1.2 (19/12)

- Every file HandPaint reads or writes (library, projects, stacks, history, manifests) is opened as UTF-8 by name, so it works on a Windows code page and under `python -I` (which ignores `PYTHONUTF8`); before, `material apply` could stop with `UnicodeDecodeError` in `library.py`. The CLI also sets its own console streams to UTF-8, and the MCP server and web editor start `hp` with UTF-8 pipes.
- Scripts that import HandPaint and use bpy in the same process now exit with their own code (0 at a normal end, 1 after an uncaught exception, the number given to `sys.exit`), not with the code bpy's exit handlers leave (5 was seen on Windows), and without bpy's "Not freed memory blocks" line. `handpaint.shutdown(code)` ends such a script on the spot. `HP_KEEP_BPY_EXIT=1` keeps bpy's own exit. `raise SystemExit(n)` is not seen; use `sys.exit(n)`. Importing `handpaint.blender_ops` also changes the working directory to a temp folder, so use absolute paths in such scripts. The CLI stays the simplest way to drive HandPaint from a pipeline.

## Changes in 0.1.3 (19/12)

- One shared Python environment for every HandPaint version (see Setup), found by `hp.cmd` and `hp`. `setup.cmd` / `setup.sh` check first, reuse an older version's `.venv` (moved, not downloaded), and install only missing packages.
- `hp doctor` and `kiem_tra_moi_truong.cmd`: environment report; `python -m handpaint.envcheck` does the same with any Python 3.11, before anything is installed.

## Changes in 0.1.4 (20/12, output QC v01)

From the output QC for Arena D16 (`handpaint-qc-v01/QC.md`):

- **BaseTex to MainTex, the short way:** `hp new MESH --size N`, `hp bake`, `hp stack init --preset maintex`, `hp basecolor import P BaseTex.png`, `hp evaluate`, `hp texture P --channel final --out MainTex.png`. The `maintex` preset adds form shading lit from straight above (copies rotated about the vertical axis agree), a cavity layer (concave) and an edge highlight (convex), each with its own opacity, mask and order. All off or at opacity 0 gives the BaseTex back pixel for pixel. The preset uses a grey palette, cavity in multiply and edge highlight in screen, so the layers only darken or lighten the BaseTex and keep its hue (a warm stone palette painted brown into grey crevices). Swap MainTex into the same material in Blender; UV, slot and size stay.
- Shading layers no longer paint the UV padding from empty bakes: a padding pixel takes the change made at its nearest island pixel, so the padding keeps the BaseTex colour and smaller mip levels do not pull a dark or brown rim into the islands.
- Bake radii in metres: `--ao-distance`, `--curv-distance`, `--bevel` on `hp new` and `hp bake` (MCP `bake_maps`: `ao_distance`, `curv_distance`, `bevel_radius`). Without them the defaults follow the largest object in the file, not the whole file, so props laid out apart in an atlas bake like each one alone. `hp bake` prints and stores the values it used (`settings_used`). `ao_distance` feeds the ao and thickness maps, `curv_distance` the curvature map that both cavity and edge highlight read.
- `hp new` names a lowpoly object without UVs (`no_uv` with `objects`) instead of joining it with all its UVs on one point; objects without faces are left out and listed; objects whose UV map has another name are merged into UV0.
- File arguments (`--out`, project paths, images) are taken relative to the folder `hp` was started in. Before, a relative `hp preview --out x.png` ended up in Blender's temp folder.
- `hp doctor` runs on a Python 3.11 that has none of the packages yet, and any command that misses a package answers `{"error": "environment", "missing": ...}` instead of a traceback.

## Smart materials (0.1.5, 22/12)

A smart material is a whole layer stack saved once and put on another model after `hp new` + `hp bake`,
like Substance Painter's smart materials. The Material Library above only keeps a palette, a joint pattern and
layer settings for one material; a smart material keeps everything:

- every layer in order, with blend, opacity, enabled, mask (bake masks such as AO and curvature, material masks,
  combined masks) and all parameters, per-material settings, the palettes of every material, joint patterns,
  the project's style knobs and look;
- image layers that are made from the bakes and the mesh (`params.recipe`). They are made again from the new
  model's own bakes and mesh, so rust variation, rock face patches, grass, cracks, edge highlights and hand
  ink follow the new shape.

Not carried over: hand strokes (`paint` layers, carving) and pictures painted for one UV layout (image layers
without a recipe). `save-from` lists them under `dropped`. `--keep-uv` keeps them anyway, which is only right
for a model with the same UVs (a variant of the same mesh).

```
hp smart list
hp smart show terrain_rock_grass_m05
hp smart save-from P.hpp --as my_cliff [--label "..."] [--keep-uv] [--force]
hp new NEW_LOW.fbx --high NEW_HIGH.fbx --size 1024 && hp bake NEW.hpp
hp smart apply my_cliff NEW.hpp [--map slot=material,... | --to material,...] [--scale auto|1|N] [--keep-style] [--no-evaluate]
hp smart regen NEW.hpp [--layer L5,L9]          # make the generated layers again (hp bake does it too)
hp smart generators                              # what a recipe can use
```

`apply` replaces the set's stack in one undo step. Material slots go to the set's materials by name when every
slot name is one of them, else in order (slot 1 to material 1 ...), or as `--map` says. `--scale auto` (the
default) scales the generators' sizes in metres (crack width and length, patch size, grass rim, edge band) by the
new model's bounding-box diagonal against the one it was saved from; `--scale 1` keeps the metres as saved.
Smart materials live in `<library>/smart/<name>/smart.json` (+ `preview.png`, and `images/` with `--keep-uv`).

**One material at a time.** `--to Roof` puts a smart material on the material `Roof` only. The layers of the other
materials stay and get a mask that keeps them off `Roof`; soft borders, ink and cracks without a mask stay on top. Style
knobs and look are left alone. Applying another one to `Roof` later replaces only what was there.

```
hp smart apply std_wall HOUSE.hpp --to Wall && hp smart apply std_roof_tile HOUSE.hpp --to Roof
```

**Standard library (0.1.9).** `std_rock`, `std_rock_grass`, `std_wall`, `std_roof_tile`, `std_wood` share one order of layers, so
what you learn on one holds for all:

| group | what it does | map |
|---|---|---|
| 01 | base colour | palette |
| 02 | dark foot, light top | position |
| 03 | rust-shaped tonal patches | rust texture |
| 04 | each stone, tile or plank its own tone | part |
| 05, 06 | dark form, light form | ao, relief, normal |
| 07 | grain of the kind (strokes, glaze, wood grain) | part, position |
| 08, 09 | dark line in creases, light line on edges, then cracks | curvature from normal + position |
| 10 | cover: grass, its colour is the role `wear` | normal, position |

For the best result the high poly has one loose piece per stone, tile or plank, rounded edges and real joints. Sizes are
metres for props of 1 to 3 m; use `--scale` for much larger or smaller ones. `tools/make_std_library.py` writes the five files.

Generated image layers: add one with a recipe and the picture is made at once, e.g.
`hp layer add P.hpp --type image --name cracks --params '{"recipe":{"gen":"cracks","material":"M_Rock","near":"M_Grass"}}'`.
Generators: `rust_variation` (rust areas of a library texture, triplanar, in two stone colours), `face_patches`
(each rock face its own value + 3 flat tiers, use blend soft_light), `grass_patches` (yellow / neutral / dark
patches + bare dirt nibbling from the rim, kind light), `grass_overhang` (grass spilling over the top of the side
faces), `cracks` (a few tapered cracks starting under the grass rim, some with a branch), `edge_highlight_mesh`
(cream rim from convex curvature + the mesh's sharp convex edges, broken into strokes), `hand_line` (ink at wall
feet, half the steep concave splits, and under the grass overhang). They read `mesh/<name>.glb` without Blender.
Changing a recipe with `hp layer update --params` makes the picture again.

Cracks (`cracks` and the `auto` recipe of a `crack_lines` layer) sit in the same places at every texture size. They are placed
on a 1024 bake; at another size a second small bake is made for it the first time (`bakes/<set>/layout`, half a minute to a
minute and a half). `<layer>.paths.json` next to a crack picture keeps its paths in metres; delete it to place them again.

Shipped: `terrain_rock_grass_m05`, the 9-layer method F approved on terrain block M05 (22/12), 12 layers, slots
`rock` and `grass` (material 1 = rock, material 2 = grass, by order). Rebuilt from its recipes on M05 it matches
the approved texture to within 1 colour level except the rock face patches layer, whose faces now get their random value
by position instead of by the order of faces in the OBJ file (same look, other faces lighter or darker).

`terrain_cliff_mossy` and `terrain_rock_bare` (0.1.7), the method approved on the 27 terrain blocks (23/12), 16
layers, one slot `main` (goes on material 1; other materials: `--map main=M_Rock`). Moss is colour only and grows on
faces turned up. Handy layers to change after applying: `11 rêu` (`coverage`, `overhang`), `08b vết nứt` (`count`,
`seed`), `09 viền sáng` (`gain`, `width`), `06 ánh sáng khối` (off for models that get rotated). Cracks at chosen
places, softened chips, water and paving stay hand work per model.

Generators added in 0.1.7: `edge_line` (thin unbroken highlight on convex mesh edges, brightens the colour below, kind
light), `brush_patches` (large flat patches near the stone's tone); `up_only` + `overhang` for `rust` / `moss` /
`dirt`; `start_on: "edges"` for `cracks`.

Web editor: tab Thư viện, section "Smart material (cả chồng lớp)": apply with a slot-to-material choice and the
detail size, or save the current stack. An image layer with a recipe has a "Tính lại từ bake" button.
MCP adds `smart_list`, `smart_show`, `smart_generators`, `smart_save`, `smart_apply`, `smart_regen`.

Composite and colour: layers mix the 0..1 numbers of the sRGB-encoded BaseTex directly (no linearisation); bake maps are read as linear data and only ever used as weights, never as colours.

## Material from a reference picture, weathering, stylized presets (0.1.6, 22/12)

**Reference picture -> smart material.** Give a picture of a material (swatch, tiling texture, material ball,
close-up) and HandPaint builds a first stack for one material of a baked model; the agent (Claude through the
MCP server, or Claude Code with the CLI) looks at the pictures and closes the gap. No API key: the agent that
drives HandPaint is the one that sees the pictures.

```
hp ref analyze REF.png [--crop x0,y0,x1,y1] [--size-m 1] [--out sheet.png]
hp ref draft P.hpp --image REF.png --material M [--replace] [--max-accents 3] [--fit-steps 2] [--save-as NAME]
hp ref compare P.hpp --image REF.png --material M [--out compare.png]
```

- `analyze`: palette roles of the main material, value and colour drift (large and fine, in metres),
  grain, ink share, accent colour groups (rust, moss, dirt, dust, stain) with share, patch size, specks and
  streaks, plus suggestions and a sheet picture. A flat background around a material ball is dropped.
- `draft`: palette, colour drift, fine detail, form light, cavity, edge, one `rust` / `moss` / `dirt` layer
  per accent, then the palette is fitted so the evaluated texture matches the picture's tones. One undo step.
- `compare`: score 0-100 (palette lightness steps, colour strength, value spread, accent shares), hints
  naming the layer and parameter to change, and a picture of reference beside texture. Shapes (cracks,
  joints, grain, ink) are not measured: look at the pictures.
- MCP: `reference_analyze`, `reference_draft`, `reference_compare`, `material_guide` (the workflow guides in
  `docs/agent/`), and prompts `material_from_reference`, `stylized_material`.

**Weathering generators** (`rust`, `moss`, `dirt`; image layers with `params.recipe`, made from the bakes):
patches placed by clusters (domain-warped noise in metres), hollows, edges, bottom and top, shaped by a
FieldKit mask (`hp01_mask_rust`, `hp01_mask_moss`, `hp01_mask_dust`) projected triplanar, cut at the exact
`coverage`, with ragged rims, speckles, streaks running down walls (rust), thinner rims and a dense core,
and a colour ramp `color_halo` -> `color` -> `color_core`. `bands` 2-4 gives painted steps. Rust defaults were
tuned on the FieldKit rust sample (about 30 % touched, 13 % past half strength).

**Stylized smart materials**: `stylized_rusty_iron`, `stylized_stone_blocks`, `stylized_mossy_rock`,
`stylized_wood_planks` (one slot `main`), built by `tools/make_stylized_presets.py` following
`docs/agent/stylized_material_workflow.md` (the Substance Painter stylized workflow mapped to HandPaint layers).

**FieldKit 01** library synced from the `codex/handpaint-020-fieldkit` branch: 28 BaseColor textures, 4 masks,
28 palette presets (`hp01_*`), see `FIELDKIT.md`. The 0.2.0 ink bake stays on that branch.

## Chiselled rock (0.1.14, 01/01/2027)

Guide in Vietnamese, with what to change for what: `docs/huong_dan_da_deo.md`.

```
bash hp smart apply chisel_rock X.hpp
bash hp ref compare X.hpp --image rock.png --material M_Rock
```

`chisel_rock` paints rock the way it is painted by hand: one tone per flat face, strokes down the face, facets with a few cracks,
grooves in three parts. It reads the flat faces of the low poly, so the shape has to be in the mesh: big cut planes and real
grooves. Bake `ao`, `normal_os`, `position` and `id`; a high poly helps the grooves.

What to turn (layer, recipe value). With `hp layer update --params` send the whole `recipe` with the changed value, not only that value; the web editor's sliders do this for you:

| To get | Change |
|---|---|
| another light | `light` in every chisel_* layer: `mixed` (default, one side; the light turns with you round the back, so the back has the tones of the front), `one`, `view4` |
| fewer or more facets | 04 and 07 `chisel_facets`, both alike: `most` (2 = a face is split in two at most, 1 = never), `size`, `facet_seed`. A top always stays whole |
| small faces kept apart | in every chisel_* layer alike: `flat` 20 and `join` 34 (degrees), lower = fewer faces are joined, 0 and 0 = none |
| fewer or more cracks | 07: `splits` per m2 (thin straight cracks from the rim of a face), `cracks` 0..1 (facet borders that open), `stamps` per m2 (cracks from pictures) |
| cracks with all their branches | 07: `stamp_tips` = `crack_full`; `crack_branching` and `crack_angular` work too |
| stronger or calmer strokes | 05 `chisel_strokes`: `amount`, `cover`, `size`; `crisp` 0 = dry bristles, 1 = flat patches with a clear edge |
| softer grooves | 09a `chisel_grooves`: `crisp` 0 = soft shadow on both sides, 1 = flat band on the shadow side; `shadow` its width |
| uneven edge light with chips | switch 10 on and 10b off |
| cracked slabs on the largest faces | switch 07c on; `picture` = `stamp_slab_01` (few large slabs) or `stamp_slab_02` (more cracks); keep `amount` low and `size` large (F: light, scaled up) |
| wide patches of light at the corners (0.1.15) | 10a `chisel_patches`, on: `amount` = strength, `crisp` = edge (0 melts into the stone, 1 nearly cut out), `size` and `length` = how wide at the corner and how far along the edge, `side` = the strip down the upright edge (0 = none), `count` corners per face at most |
| patches that stand out more, in peach (0.1.15) | 10a off, 10a2 `chisel_patches_warm` and 10a3 on; 10a2 `lift` and `warm` = lighter and warmer than the stone, 10a3 `amount` = the stone round it a step darker (-0.11, strong -0.17) |
| chipped edges from a picture | switch 10c `chisel_strip` on; `level` = `light`, `medium`, `heavy` or `hard`, `size` its width |
| a large gash | switch 07b on; `picture` = `stamp_gash_01`, `stamp_break_01`, `stamp_rubble_01` or `stamp_diagonal_01` |
| one of F's rock sheets | switch 07c on; `picture` = `van_da_mang_lon_xam`, `van_da_nut_cheo_xam` and so on, see "Rock sheets" |
| colours | the palette: light = top, base = lit, shadow = half, cavity = turned away, wear = violet rim, ink, edge |

Faces: triangles within `angle` degrees form one face; faces under `min_area` or `min_width` are bevels and go to the face next to
them. Then neighbours that lie nearly flat together (`flat`), and small faces with the neighbour they bend to least (`join`, under
`small` m2), become one. A hollow border is never crossed: that is where two blocks meet, and it gets a groove. Sizes are metres for a block of about 2 m across its box and are scaled when the material is applied.

### Mask nodes

Besides `bake`, `material`, `op` and `value`, a mask (and the `source` of `tone` and `slope_blur`) can be:

```
{"noise": "fbm" | "cells" | "streaks" | "spots", "scale": 0.1, "octaves": 3, "seed": 1, "stretch": [1, 1, 1]}
{"alpha": "paint_patches", "tile": 0.9}                 a library alpha from three sides, no UV seams; tile in metres
{"layer": "L4", "read": "alpha" | "grey" | "result"}    a layer below, by id or name; it may be switched off
```

Any node takes `levels`, `gamma`, `invert`, `steps`, and before those a list of filters, in metres:

```
"filter": [{"blur": 0.01}, {"warp": 0.02, "scale": 0.1}, {"slope_blur": 0.02, "scale": 0.03, "mode": "min"}]
```

`slope_blur` with `min` eats into the edge of a mask, `max` lets it run out, `avg` smears it.

## Tests

`hp selftest` runs the test suite in `tests/` (about 1 minute, standard library only, nothing to install).
On Windows, double-click `test.cmd`. Add `--slow` to also import a mesh from scratch (bake, layers, default look).

What it covers: mesh and UV check, smart materials (save, apply to another model, generated layers), the texture is the same every time for the same stack,
undo after layer, palette and look edits, region colours, web and Unity export files,
the MCP tool list (and that it has no lock tool), edits and undo through MCP,
the web editor's guards (writes need the page's token, lock needs the typed project name),
brushes and carving, coloured light bake, base colour import and cel mode export.
Run it after setup, and before and after any change to the code.
