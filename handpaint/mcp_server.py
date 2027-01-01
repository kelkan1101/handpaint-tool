"""HandPaint MCP server (stdio, JSON-RPC 2.0, MCP protocol).

Every tool runs the same `hp` command an artist or a script would run, in its own process,
so the CLI and MCP can never drift apart and a crash in Blender never takes the server down.
Write tools accept `preview: true` and then also return a small picture of the result.

There is no tool that locks or unlocks a material: `request_lock` only asks the artist.

Run: bash hp mcp [--project path/to/asset.hpp]
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

from .cli import VERSION

ROOT = Path(__file__).resolve().parent.parent
PROTOCOLS = ["2025-06-18", "2025-03-26", "2024-11-05"]

S_SET = {"type": "string", "description": "texture set (default: the only/first set)"}
S_PREVIEW = {"type": "boolean", "description": "also return a 384 px picture of the result (iso_game)"}
S_PROJECT = {"type": "string", "description": "project folder (.hpp); default: the open project"}
LAYER_TYPES = ["fill", "base_palette", "region_fill", "color_variation", "form_light", "contact_shadow",
               "cavity", "edge_highlight", "wear", "brush_breakup", "lineart", "paint", "color_light", "image",
               "gradient_map", "thickness_glow", "slope_blur", "stylize", "final_pass", "material_blend", "crack_lines"]
ROLES = ["base", "light", "shadow", "edge", "cavity", "ink", "wear"]
CAMERAS = {"type": "string", "description": "iso_game, front, three_quarter, top, back, or a camera saved by camera_solve"}
CRACK = {"type": "object", "properties": {
    "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
               "description": "first point = where the crack opens. [x,y,z] in metres, or [px,py] when camera is given"},
    "brush": {"type": "string", "description": "crack_brush_list; default nut_chinh"},
    "width": {"type": "number", "description": "metres at the widest; default the brush's"},
    "strength": {"type": "number"}, "seed": {"type": "integer"}}, "required": ["points"]}
STROKE = {
    "type": "object",
    "description": ("One stroke. space 'pos': points [[x,y,z]] in metres, object space, Z up, radius in metres. "
                    "space 'uv': points [[u,v]], radius in UV units. space 'screen': points [[x,y]] in pixels on "
                    "a render_preview tile, with camera and res, radius in pixels. Give color (#rrggbb), role "
                    "(palette role of the material underneath) or erase: true. Add brush (a preset) or tip (an alpha picture) "
                    "to stamp a textured brush instead of a plain round line."),
    "properties": {
        "space": {"type": "string", "enum": ["pos", "uv", "screen"]},
        "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
        "radius": {"type": "number"},
        "color": {"type": "string"}, "role": {"type": "string", "enum": ROLES},
        "erase": {"type": "boolean"},
        "opacity": {"type": "number"}, "hardness": {"type": "number"}, "jitter": {"type": "number"},
        "camera": CAMERAS, "res": {"type": "integer"},
        "restore": {"type": "boolean", "description": "carve only: put the layer's alpha back"},
        "brush": {"type": "string", "description": "brush preset (brush_list); its values fill fields left out"},
        "tip": {"type": "string", "description": "alpha tip picture (brush_list tips); stamps dabs along the line"},
        "spacing": {"type": "number"}, "flow": {"type": "number"}, "angle": {"type": "number"},
        "angle_jitter": {"type": "number"}, "size_jitter": {"type": "number"}, "scatter": {"type": "number"},
        "follow": {"type": "boolean"}, "seed": {"type": "integer"},
        "tips": {"type": "array", "items": {"type": "string"},
                 "description": "several tip pictures; each dab takes one by lot, so a row of dabs does not repeat"},
        "flip": {"type": "boolean", "description": "mirror about half of the dabs left to right"},
        "lay": {"type": "string", "enum": ["wrap", "flat"],
                "description": "flat: the tip lies whole on the face under the dab and runs on over bevels; default wrap"},
        "pressure": {"type": "array", "items": {"type": "number"},
                     "description": "pen pressure 0..1, one per point; scales flow along a tip stroke"},
        "mirror": {"type": "string", "enum": ["x", "y", "z"],
                   "description": "pos strokes: also paint the stroke mirrored across the model's middle on this axis"},
    },
    "required": ["space", "points", "radius"],
}


def _obj(props: dict, required=(), desc=None):
    d = {"type": "object", "properties": {"project": S_PROJECT, **props}}
    if required:
        d["required"] = list(required)
    return d


TOOLS = [
    ("project_create", "Create a project from a lowpoly mesh with UVs (glb, fbx, obj). Opens it for later calls.",
     _obj({"mesh_path": {"type": "string"}, "name": {"type": "string"}, "out": {"type": "string"},
           "resolution": {"type": "integer", "enum": [256, 512, 1024, 2048, 4096]},
           "high_mesh": {"type": "string", "description": "optional highpoly for baking"},
           "ready": {"type": "boolean", "description": "also bake, make ink lines, add the basic layers and "
                     "evaluate in the same call (about 30 s to 2 min); default false"},
           "style_preset": {"type": "string"}}, ["mesh_path"])),
    ("project_open", "Open a project (.hpp folder) for the following calls and return its status.",
     _obj({"path": {"type": "string"}}, ["path"])),
    ("project_status", "Sets, bakes, layers, ink, regions, style knobs, lock state and open problems.", _obj({})),
    ("bake_maps", "Bake maps with Blender (about a minute at 1024).",
     _obj({"set": S_SET, "maps": {"type": "array", "items": {"type": "string"}},
           "samples": {"type": "integer"},
           "bevel_radius": {"type": "number", "description": "metres; saved to the project"},
           "ao_distance": {"type": "number", "description": "AO/thickness ray length in metres; saved"},
           "curv_distance": {"type": "number", "description": "curvature ray length in metres; saved"}})),
    ("stack_init", "Create the layer stack (preset basic: 11 layers; maintex: top-lit form, cavity, edge highlight over an imported BaseTex; or empty).",
     _obj({"set": S_SET, "preset": {"type": "string", "enum": ["basic", "maintex", "empty"]},
           "force": {"type": "boolean"}, "preview": S_PREVIEW})),
    ("layer_list", "Layers bottom first, with all parameters.", _obj({"set": S_SET})),
    ("layer_add", "Add a layer. index 0 = bottom; default top. material_blend softens the border between two materials "
                  "(params a = ground material, b = cover such as moss, style brush | fade | steps, width_a and width_b in "
                  "metres, ragged, spots, strength); it goes under ink, cracks and hand strokes by default and follows "
                  "every later colour change.",
     _obj({"set": S_SET, "type": {"type": "string", "enum": LAYER_TYPES}, "name": {"type": "string"},
           "params": {"type": "object"}, "blend": {"type": "string"}, "opacity": {"type": "number"},
           "mask": {"type": "object"}, "index": {"type": "integer"}, "preview": S_PREVIEW}, ["type"])),
    ("layer_update", "Change a layer: params are merged; enabled, opacity, blend, name, mask (null removes).",
     _obj({"set": S_SET, "layer_id": {"type": "string"}, "params": {"type": "object"},
           "name": {"type": "string"}, "opacity": {"type": "number"}, "blend": {"type": "string"},
           "enabled": {"type": "boolean"}, "mask": {"type": ["object", "null"]}, "preview": S_PREVIEW},
          ["layer_id"])),
    ("layer_remove", "Remove a layer.", _obj({"set": S_SET, "layer_id": {"type": "string"},
                                              "preview": S_PREVIEW}, ["layer_id"])),
    ("layer_move", "Move a layer to a new index (0 = bottom).",
     _obj({"set": S_SET, "layer_id": {"type": "string"}, "to": {"type": "integer"}, "preview": S_PREVIEW},
          ["layer_id", "to"])),
    ("mask_set", "Set a layer mask (node tree JSON: bake, material, op, value, noise, alpha, layer, with filters; README Mask nodes) or null to remove it.",
     _obj({"set": S_SET, "layer_id": {"type": "string"}, "mask": {"type": ["object", "null"]},
           "preview": S_PREVIEW}, ["layer_id", "mask"])),
    ("palette_get", "Palette colours per material and role.", _obj({"set": S_SET})),
    ("palette_set", "Set one palette colour.",
     _obj({"set": S_SET, "material": {"type": "string"}, "role": {"type": "string", "enum": ROLES},
           "color": {"type": "string"}, "preview": S_PREVIEW}, ["material", "role", "color"])),
    ("palette_tint", "Recolour a whole material palette from one new base colour (shades follow).",
     _obj({"set": S_SET, "material": {"type": "string"}, "color": {"type": "string"},
           "preview": S_PREVIEW}, ["material", "color"])),
    ("lineart_generate", "Ink strokes from hard edges, material borders and open edges.",
     _obj({"set": S_SET, "angle": {"type": "number", "description": "degrees, default 30"},
           "preview": S_PREVIEW})),
    ("lineart_list", "Ink strokes with id, kind, length and edits, a page at a time (default 100; "
     "next_offset is set when there are more).",
     _obj({"set": S_SET, "kind": {"type": "string", "enum": ["hard_edge", "material_border", "open_edge"]},
           "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
           "offset": {"type": "integer", "minimum": 0}})),
    ("lineart_edit", "Turn ink strokes off/on or change their width factor.",
     _obj({"set": S_SET, "stroke_ids": {"type": "array", "items": {"type": "string"}},
           "enabled": {"type": "boolean"}, "width": {"type": "number"}, "preview": S_PREVIEW},
          ["stroke_ids"])),
    ("pattern_get", "Stone pattern per material.", _obj({"set": S_SET})),
    ("pattern_set", "Joint pattern for a material: none, ashlar (stone courses), flagstone (paving), "
     "bricks, planks (wood), shingles (roof tiles), panels (metal), clumps (leaves), rings (round paving around cx, cy).",
     _obj({"set": S_SET, "material": {"type": "string"},
           "type": {"type": "string", "enum": ["none", "ashlar", "flagstone", "bricks", "planks",
                                               "shingles", "panels", "clumps", "rings"]},
           "params": {"type": "object"}, "preview": S_PREVIEW}, ["material", "type"])),
    ("material_list", "Material Library entries (shared by all projects): name, group, pattern, palette.",
     _obj({"group": {"type": "string", "enum": ["stone", "brick", "wood", "roof_tile", "cloth", "metal",
                                                 "foliage"]}})),
    ("material_show", "One Material Library entry in full: palette, joint pattern, layer settings.",
     _obj({"name": {"type": "string"}}, ["name"])),
    ("material_apply", "Put a library material on materials of the texture set: palette, joints and its "
     "own layer settings. Other materials keep theirs. One undo step.",
     _obj({"set": S_SET, "name": {"type": "string"},
           "materials": {"type": "array", "items": {"type": "string"},
                         "description": "mesh materials to change; leave out when the set has one"},
           "preview": S_PREVIEW}, ["name"])),
    ("material_save", "Store one material of the set as a new library entry for later assets. "
     "Will not replace an entry unless force is true.",
     _obj({"set": S_SET, "material": {"type": "string"}, "as_name": {"type": "string"},
           "group": {"type": "string"}, "label": {"type": "string"}, "description": {"type": "string"},
           "force": {"type": "boolean"}}, ["material", "as_name"])),
    ("smart_list", "Smart materials (whole layer stacks saved for reuse, shared by all projects): name, "
     "material slots, palettes, how many layers and how many are generated from the bakes.", _obj({})),
    ("smart_show", "One smart material in full: slots, every layer, style, what was left out when it was saved.",
     _obj({"name": {"type": "string"}}, ["name"])),
    ("smart_generators", "Generators an image layer recipe can use (params.recipe = {gen, ...}): such a layer is "
     "made from the bakes + mesh, so a smart material can make it again on another model.", _obj({})),
    ("smart_save", "Save the whole layer stack of a texture set (order, blend, opacity, masks, params, palettes, "
     "joint patterns, style, generated image layers) as a smart material. Hand strokes and pictures painted "
     "for this UV layout are left out unless keep_uv (same UVs only).",
     _obj({"set": S_SET, "as_name": {"type": "string"}, "label": {"type": "string"},
           "description": {"type": "string"}, "keep_uv": {"type": "boolean"}, "force": {"type": "boolean"}},
          ["as_name"])),
    ("smart_apply", "Replace the stack of a texture set with a smart material (one undo step) after the model "
     "is imported and baked: palettes and layers go on the set's materials (by name, else in order, or by map), "
     "generated image layers are made from this model's bakes and mesh, then the albedo is evaluated.",
     _obj({"set": S_SET, "name": {"type": "string"},
           "map": {"type": "object", "description": "slot -> material of this set, e.g. {\"M05_Rock\": \"Cliff_Rock\"}"},
           "to": {"type": "array", "items": {"type": "string"}, "description": "put it on these materials only and keep "
                  "the layers of the other materials, e.g. [\"Roof\"]; leave map out then"},
           "scale": {"type": "string", "description": "auto (default: by model size), 1 (metres as saved) or a number"},
           "keep_style": {"type": "boolean"}, "preview": S_PREVIEW}, ["name"])),
    ("smart_regen", "Make the generated image layers again from the current bakes and mesh (after a re-bake or "
     "a recipe change), then evaluate.",
     _obj({"set": S_SET, "layers": {"type": "array", "items": {"type": "string"}}, "preview": S_PREVIEW})),
    ("material_guide", "The stylized material workflow HandPaint follows (layer order, what each layer is for, "
     "how to read a reference picture, the shipped stylized smart materials). Read it before building a material "
     "from a picture or from scratch. topic: workflow (default), reference, presets.",
     _obj({"topic": {"type": "string", "enum": ["workflow", "reference", "presets"]}})),
    ("reference_analyze", "Read a material reference picture (a swatch, tile, material ball or close-up): palette "
     "roles of the main material, value and colour drift, grain, ink share, and accent colour groups (rust, moss, "
     "dirt, dust, stain) with share, patch size in metres, specks and streaks. Returns a sheet picture. "
     "size_m = metres the picture shows across (default 1). No project needed.",
     _obj({"image_path": {"type": "string"}, "crop": {"type": "array", "items": {"type": "integer"},
                                                     "description": "x0, y0, x1, y1 pixels"},
           "size_m": {"type": "number"}}, ["image_path"])),
    ("reference_draft", "First layer stack for one material of the open (baked) project from a reference picture, "
     "in one undo step: palette, colour drift, fine detail, form light, cavity, edge, one rust / moss / dirt layer "
     "per accent group, then the palette is fitted so the evaluated texture matches the picture's tones. "
     "replace drops the layers already masked to that material. save_as also saves it as a smart material.",
     _obj({"set": S_SET, "material": {"type": "string"}, "image_path": {"type": "string"},
           "crop": {"type": "array", "items": {"type": "integer"}}, "size_m": {"type": "number"},
           "replace": {"type": "boolean"}, "max_accents": {"type": "integer", "minimum": 0, "maximum": 6},
           "fit_steps": {"type": "integer", "minimum": 0, "maximum": 4},
           "save_as": {"type": "string"}, "label": {"type": "string"}, "force": {"type": "boolean"},
           "preview": S_PREVIEW}, ["material", "image_path"])),
    ("reference_compare", "Evaluate the stack and score one material's texture against the reference picture "
     "(0-100): palette lightness steps, colour strength, value spread, accent shares. Hints name the layer and "
     "parameter to change. Returns the picture beside the texture (and a render with preview: true). Change "
     "layers with layer_update, compare again, then smart_save.",
     _obj({"set": S_SET, "material": {"type": "string"}, "image_path": {"type": "string"},
           "crop": {"type": "array", "items": {"type": "integer"}}, "size_m": {"type": "number"},
           "preview": S_PREVIEW}, ["material", "image_path"])),
    ("palette_extract", "Pull a 7-role palette (and accent colours such as moss) from a reference "
     "picture. Give material to also put it on that material of the open project.",
     _obj({"image_path": {"type": "string"}, "crop": {"type": "array", "items": {"type": "integer"},
                                                     "description": "x0, y0, x1, y1 pixels"},
           "material": {"type": "string"}, "set": S_SET, "save_as": {"type": "string"},
           "group": {"type": "string"}, "swatch": {"type": "boolean", "description": "return a swatch picture"},
           "preview": S_PREVIEW}, ["image_path"])),
    ("region_list", "Regions enclosed by ink (stones, slabs, faces): id, material, area, centre, colour.",
     _obj({"set": S_SET, "material": {"type": "string"}, "limit": {"type": "integer"}})),
    ("region_update", "Colour regions (color or palette role), merge them into another, or clear edits.",
     _obj({"set": S_SET, "region_ids": {"type": "array", "items": {"type": "string"}},
           "color": {"type": "string"}, "role": {"type": "string", "enum": ROLES},
           "merge_into": {"type": "string"}, "clear": {"type": "boolean"}, "preview": S_PREVIEW},
          ["region_ids"])),
    ("paint_strokes", "Paint strokes on a paint layer (new one under the ink unless layer_id is given). "
                      "With carve_layer, the strokes cut holes in that layer's alpha instead (any layer type; "
                      "a stroke with restore: true puts the alpha back).",
     _obj({"set": S_SET, "strokes": {"type": "array", "items": STROKE}, "layer_id": {"type": "string"},
           "carve_layer": {"type": "string"}, "brush": {"type": "string"},
           "name": {"type": "string"}, "clear": {"type": "boolean"}, "preview": S_PREVIEW}, ["strokes"])),
    ("brush_list", "Brush presets (name, tip, hardness, spacing, flow, jitters) and alpha tip pictures.", _obj({})),
    ("look_list", "Ready-made art directions (looks), e.g. bright anime cel shading. Each sets style knobs, layers, palette and the game shader at once.", _obj({})),
    ("look_apply", "Apply a look to the project (undo takes it back). Re-applying never stacks: the palette starts from the one before the first look.",
     _obj({"name": {"type": "string"}, "set": S_SET, "preview": S_PREVIEW,
           "only": {"type": "string", "enum": ["auto", "display", "all"],
                    "description": "display: change the game light and outline, never the painted texture; all: also knobs, layers "
                                   "and palettes; auto (default): display when the project shows an imported picture"}}, ["name"])),
    ("basecolor_import", "Add a picture made for the mesh's UVs (PNG, JPG, TGA...) as a base colour layer, above the "
                         "palette layers and below the lighting, wear and ink layers, so those still work on top of it. "
                         "Pictures added one after another stack in that order, the newest on top. "
                         "Resized to the bake size. Undo takes it back.",
     _obj({"image": {"type": "string", "description": "path to the picture on this computer"}, "set": S_SET,
           "material": {"type": "string", "description": "only on these materials, comma separated"},
           "opacity": {"type": "number"}, "flip_v": {"type": "boolean", "description": "flip top to bottom"},
           "index": {"type": "integer", "description": "position in the stack, 0 = bottom"},
           "preview": S_PREVIEW}, ["image"])),
    ("pbr_import", "Turn a PBR texture set (albedo, AO, height, normal, roughness, metallic) into hand-painted "
                   "layers: the albedo becomes a base colour image layer, and the other maps become 'tone' layers "
                   "(cavity shadow from AO, edge highlights and grooves from height or normal, light and dark "
                   "facets from the normal, darker metal, small shine spots). Everything ends up in the albedo; "
                   "the game shader never uses the maps. Give a folder (roles guessed from file names) or each map. "
                   "Re-importing replaces the earlier 'PBR:' layers. Undo takes it back.",
     _obj({"dir": {"type": "string", "description": "folder with the maps on this computer"},
           "index": {"type": "integer", "description": "layer position of the first new layer"},
           "albedo": {"type": "string"}, "ao": {"type": "string"}, "height": {"type": "string"},
           "normal": {"type": "string"}, "roughness": {"type": "string"}, "metallic": {"type": "string"},
           "normal_format": {"type": "string", "enum": ["gl", "dx"], "description": "default: guessed, else gl"},
           "flip_v": {"type": "boolean"}, "strength": {"type": "number", "description": "0..2, default 1"},
           "material": {"type": "string", "description": "only on these materials, comma separated"},
           "keep_base": {"type": "boolean", "description": "skip the albedo layer, keep the tool's own colours"},
           "keep_pattern_ink": {"type": "boolean", "description": "keep the tool's stone joint ink when an albedo is imported"},
           "no_layers": {"type": "boolean", "description": "only store the maps (for masks named pbr_*)"},
           "texture": {"type": "string", "description": "a tiling set from the asset library (assets_list); "
                                                        "wrapped around the mesh on 3 axes"},
           "projection": {"type": "string", "enum": ["uv", "triplanar"]},
           "tile": {"type": "number", "description": "triplanar: metres one repeat covers (default 1)"},
           "slot": {"type": "string", "description": "keep this set apart (e.g. stone, metal) so several can "
                                                     "sit on one mesh, usually with material"},
           "only": {"type": "string", "description": "only these maps, comma separated (e.g. albedo)"},
           "set": S_SET, "preview": S_PREVIEW})),
    ("camera_solve", "Work out the camera of a reference picture from 6 or more point pairs and save it, so cracks, "
                     "strokes, inspect_point and render_preview can use it with pixels measured on the picture.",
     _obj({"image": {"type": "string", "description": "picture file on this computer"}, "name": {"type": "string"},
           "pairs": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
                     "description": "[[px, py, x, y, z], ...]: a pixel on the picture and the same spot on the model in metres; "
                                    "corners at different depths, not all on one face"}}, ["image", "pairs"])),
    ("camera_list", "Cameras saved in this project and how well each one fits its picture.", _obj({})),
    ("crack_brush_list", "Crack brushes: how width, darkness, kinks and branches run along a line.", _obj({})),
    ("crack_add", "Draw cracks: each is a line on the model with a crack brush, darker core and thin light rim taken from the "
                  "colours below. With camera, points are pixels on that camera's picture. Goes on the crack_lines layer, "
                  "made when missing.",
     _obj({"set": S_SET, "lines": {"type": "array", "items": CRACK}, "camera": CAMERAS,
           "res": {"type": "integer", "description": "picture size the pixels are measured on; default the saved camera's"},
           "layer_id": {"type": "string"}, "new_layer": {"type": "boolean"}, "clear": {"type": "boolean"},
           "material": {"type": "string", "description": "new layer: only on this material"},
           "level": {"type": "string", "enum": ["vua", "nhat"], "description": "new layer: normal, or 30% fainter at half width"},
           "preview": S_PREVIEW}, ["lines"])),
    ("crack_list", "Crack layers and their lines (ids, brushes, ends).", _obj({"set": S_SET})),
    ("crack_remove", "Remove crack lines by id.",
     _obj({"set": S_SET, "ids": {"type": "array", "items": {"type": "string"}}, "layer_id": {"type": "string"},
           "preview": S_PREVIEW}, ["ids"])),
    ("crack_level", "How strongly all cracks of a layer show: vua (normal) or nhat (30% fainter, half width).",
     _obj({"set": S_SET, "level": {"type": "string", "enum": ["vua", "nhat"]}, "layer_id": {"type": "string"},
           "preview": S_PREVIEW}, ["level"])),
    ("assets_list", "The asset library: brush alphas (usable as brush tips by name) and tiling PBR texture sets "
                    "(usable with pbr_import texture), each with its source and licence.",
     _obj({"kind": {"type": "string", "enum": ["alpha", "texture"]}})),
    ("assets_add", "Add a downloaded alpha picture or PBR texture set (a folder, zip or picture on this computer) "
                   "to the library. Only pictures are copied, re-saved as PNG. The licence is required and kept.",
     _obj({"path": {"type": "string"}, "kind": {"type": "string", "enum": ["alpha", "texture"]},
           "license": {"type": "string", "description": "e.g. CC0-1.0"}, "name": {"type": "string"},
           "label": {"type": "string"}, "source": {"type": "string"}, "url": {"type": "string"},
           "author": {"type": "string"}, "force": {"type": "boolean"}}, ["path", "kind", "license"])),
    ("pbr_maps", "List the PBR maps stored in the project and the derived mask sources (pbr_occlusion, "
                 "pbr_ridge, pbr_groove, pbr_lit, pbr_shade, pbr_shine...; with a slot they end in @slot).",
     _obj({"set": S_SET, "slot": {"type": "string"}})),
    ("light_bake", "Freeze a color_light layer (a coloured light painted in steps, with an optional hand-drawn line "
                   "on the light/shadow boundary) into image layers. The color_light layer is switched off, not removed. "
                   "Add one with layer_add type color_light; params azimuth, elevation (degrees, Z up), light_color, "
                   "light_amount, shadow_color, shadow_amount, wrap, bands, softness, line, line_color, line_width_px, "
                   "line_opacity, line_jitter, line_scale, line_all_steps.",
     _obj({"layer_id": {"type": "string"}, "set": S_SET, "preview": S_PREVIEW}, ["layer_id"])),
    ("style_get", "Style knobs 0..1 (0.5 = defaults).", _obj({})),
    ("style_set", "Set style knobs and/or start from a preset.",
     _obj({"knobs": {"type": "object", "properties": {k: {"type": "number"} for k in
                     ["light_dark", "edge_emphasis", "cleanliness", "detail_density", "warmth"]}},
           "preset": {"type": "string"}, "preview": S_PREVIEW})),
    ("shader_get", "Game shader settings (cast shadow tint, silhouette outline) used by web and Unity.", _obj({})),
    ("shader_set", "Change game shader settings: shadow_tint, shadow_strength, shadow_softness, outline_color, "
                   "outline_width_px, outline_opacity, outline_jitter (0..1, hand-drawn thick-thin outline), outline_jitter_scale (m), exposure, ambient_tint. "
                   "light_mode: baked (light painted in the texture, default) or cel (texture keeps flat paint, the shader splits the game light into steps "
                   "using each material's palette); cel tuning: cel_bands (2, 3 or auto), cel_softness (0..1 or auto), cel_wrap (0..1 or auto), "
                   "cel_shadow_mix (0..1, shadow colour toward shadow_tint). Only light_mode changes which texture is exported.",
     _obj({"values": {"type": "object", "description": "name: value"}}, ["values"])),
    ("export_web", "Write <name>.glb, albedo PNGs, <name>.handpaint.json and hp_material.js for a three.js game. "
                   "Uses the locked texture if locked, else the current draft (state says which).",
     _obj({"out": {"type": "string", "description": "folder; default <project>/export/web"}})),
    ("export_unity", "Export for Unity (URP): FBX, albedo, shader and import script. Give target (an id linked with "
                     "unity_link) or unity + id to write straight into a Unity project: it updates in place, keeps "
                     "every file name and GUID, touches only changed files and changes nothing if it fails. "
                     "Without them it writes a folder and zip. Uses the locked texture if locked, else the draft.",
     _obj({"target": {"type": "string", "description": "asset id of a linked Unity target"},
           "unity": {"type": "string", "description": "Unity project folder (with Assets and ProjectSettings)"},
           "id": {"type": "string", "description": "asset id: folder under Assets/HandPaint/Assets"},
           "force": {"type": "boolean", "description": "take over an asset folder another HandPaint project wrote"},
           "out": {"type": "string", "description": "folder when not writing into Unity; default <project>/export/unity"}})),
    ("unity_link", "Tie this project to a Unity project folder and an asset id, so exports go there by id.",
     _obj({"unity": {"type": "string"}, "id": {"type": "string"}, "force": {"type": "boolean"}}, ["unity"])),
    ("unity_targets", "The Unity targets linked to this project.", _obj({})),
    ("evaluate", "Compute the albedo texture (about 5 s at 1024).", _obj({"set": S_SET})),
    ("render_preview", "Picture of the mesh from one or more cameras, side by side.",
     _obj({"set": S_SET, "cameras": {"type": "array", "items": CAMERAS},
           "light": {"type": "string", "enum": ["flat", "game"]},
           "channel": {"type": "string",
                       "description": "final, upto:<layer>, solo:<layer>, regions, ink, bake:<map>"},
           "overlay": {"type": "string", "enum": ["regions", "ink"]},
           "size": {"type": "integer"}, "with_uv": {"type": "boolean"}})),
    ("inspect_point", "What is at a point: material, region, bake values, and with layers: true the colour "
                      "after each layer. Give uv [u,v], pos [x,y,z] or screen [x,y] with camera and res.",
     _obj({"set": S_SET, "uv": {"type": "array", "items": {"type": "number"}},
           "pos": {"type": "array", "items": {"type": "number"}},
           "screen": {"type": "array", "items": {"type": "number"}},
           "camera": CAMERAS, "res": {"type": "integer"},
           "layers": {"type": "boolean"}})),
    ("history_list", "Edits of the layer stack, oldest first.", _obj({"set": S_SET})),
    ("history_undo", "Undo the last stack edit(s).",
     _obj({"set": S_SET, "steps": {"type": "integer"}, "preview": S_PREVIEW})),
    ("request_lock", "Ask the artist to lock the set. Agents cannot lock or unlock.",
     _obj({"set": S_SET, "note": {"type": "string"}})),
]
WRITE_TOOLS = {n for n, _, s in TOOLS if "preview" in s["properties"]}


class Server:
    def __init__(self, default_project=None):
        self.project = str(Path(default_project).resolve()) if default_project else None

    # ------------------------------------------------------------------ hp runner
    def hp(self, argv):
        from .cli import in_process_ok, run_in_process

        if in_process_ok(argv):
            try:
                return run_in_process(argv)
            except Exception as e:
                return {"ok": False, "error": "hp_failed", "message": str(e)}
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env["PYTHONUTF8"] = "1"   # UTF-8 files and pipes even on a Windows code page
        r = subprocess.run([sys.executable, "-m", "handpaint.cli", *argv], cwd="/tmp" if os.path.isdir("/tmp") else None,
                           env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        try:
            out = json.loads(r.stdout) if r.stdout.strip() else None
        except json.JSONDecodeError:
            out = None
        if out is None:
            tail = "\n".join(r.stderr.strip().splitlines()[-12:])
            out = {"ok": False, "error": "hp_failed", "message": f"hp exited with {r.returncode}", "log": tail}
        return out

    def proj(self, args):
        p = args.get("project") or self.project
        if not p:
            raise ToolError("no_project: call project_open or project_create first, or pass project")
        return p

    # ------------------------------------------------------------------ tools
    def call(self, name, args):
        A = []
        def opt(flag, key, fmt=str):
            if args.get(key) is not None:
                A.extend([flag, fmt(args[key])])
        def set_opt():
            opt("--set", "set")

        j = lambda v: json.dumps(v, ensure_ascii=False)
        if name == "project_create":
            A = ["new", args["mesh_path"]]
            opt("--name", "name"); opt("--out", "out"); opt("--size", "resolution"); opt("--high", "high_mesh")
            if args.get("ready"):
                A.append("--ready")
            res = self.hp(A)
            if res.get("ok"):
                self.project = res["project"]
                if args.get("style_preset"):
                    res["style"] = self.hp(["style", "set", self.project, "--preset", args["style_preset"]])
            return res, None
        if name == "project_open":
            path = str(Path(args["path"]).expanduser().resolve())
            res = self.hp(["status", path])
            if res.get("ok"):
                self.project = path
            return res, None
        if name == "material_list":
            A = ["material", "list"]; opt("--group", "group")
            return self.hp(A), None
        if name == "material_show":
            return self.hp(["material", "show", args["name"]]), None
        if name == "smart_list":
            return self.hp(["smart", "list"]), None
        if name == "smart_show":
            return self.hp(["smart", "show", args["name"]]), None
        if name == "smart_generators":
            return self.hp(["smart", "generators"]), None
        if name == "palette_extract":
            A = ["palette", "extract", str(Path(args["image_path"]).expanduser().resolve())]
            if args.get("crop"):
                A += ["--crop", ",".join(str(int(v)) for v in args["crop"])]
            if args.get("material"):
                A += ["--project", self.proj(args), "--material", args["material"]]; set_opt()
            opt("--save-as", "save_as"); opt("--group", "group")
            sw = None
            if args.get("swatch"):
                import tempfile
                sw = str(Path(tempfile.mkdtemp(prefix="hp_sw_")) / "swatch.png")
                A += ["--out", sw]
            res = self.hp(A)
            img = res.get("swatch") if res.get("ok") else None
            if res.get("ok") and args.get("material") and args.get("preview"):
                pv = ["preview", self.proj(args), "--size", "384"] + (["--set", args["set"]] if args.get("set") else [])
                pr = self.hp(pv)
                if pr.get("ok"):
                    img = pr.get("image")
                else:
                    res["preview_error"] = pr
            return res, img
        if name == "material_guide":
            return {"ok": True, "topic": args.get("topic") or "workflow",
                    "text": guide_text(args.get("topic") or "workflow")}, None
        if name == "reference_analyze":
            import tempfile
            sheet = str(Path(tempfile.mkdtemp(prefix="hp_ref_")) / "reference_sheet.png")
            A = ["ref", "analyze", str(Path(args["image_path"]).expanduser().resolve()), "--out", sheet]
            if args.get("crop"):
                A += ["--crop", ",".join(str(int(v)) for v in args["crop"])]
            opt("--size-m", "size_m")
            res = self.hp(A)
            return res, res.get("sheet") if res.get("ok") else None
        if name in ("reference_draft", "reference_compare"):
            P = self.proj(args)
            A = ["ref", "draft" if name == "reference_draft" else "compare", P,
                 "--image", str(Path(args["image_path"]).expanduser().resolve()), "--material", args["material"]]
            set_opt(); opt("--size-m", "size_m")
            if args.get("crop"):
                A += ["--crop", ",".join(str(int(v)) for v in args["crop"])]
            if name == "reference_draft":
                opt("--max-accents", "max_accents"); opt("--fit-steps", "fit_steps")
                opt("--save-as", "save_as"); opt("--label", "label")
                if args.get("replace"):
                    A.append("--replace")
                if args.get("force"):
                    A.append("--force")
            res = self.hp(A)
            img = res.get("image") if res.get("ok") else None
            if res.get("ok") and args.get("preview"):
                pr = self.hp(["preview", P, "--size", "384"] + (["--set", args["set"]] if args.get("set") else []))
                if pr.get("ok"):
                    img = _stack_images([img, pr.get("image")]) if img else pr.get("image")
                else:
                    res["preview_error"] = pr
            return res, img
        if name in ("assets_list", "assets_add"):
            if name == "assets_list":
                A = ["assets", "list"]; opt("--kind", "kind")
            else:
                A = ["assets", "add", args["path"], "--kind", args["kind"], "--license", args["license"]]
                for k in ("name", "label", "source", "url", "author"):
                    opt("--" + k, k)
                if args.get("force"):
                    A.append("--force")
            return self.hp(A), None
        P = self.proj(args)
        if name == "project_status":
            A = ["status", P]
        elif name == "bake_maps":
            A = ["bake", P]; set_opt(); opt("--samples", "samples"); opt("--bevel", "bevel_radius")
            opt("--ao-distance", "ao_distance"); opt("--curv-distance", "curv_distance")
            if args.get("maps"):
                A += ["--maps", ",".join(args["maps"])]
        elif name == "stack_init":
            A = ["stack-init", P]; set_opt(); opt("--preset", "preset")
            if args.get("force"):
                A.append("--force")
        elif name == "layer_list":
            A = ["layer", "list", P]; set_opt()
        elif name == "layer_add":
            A = ["layer", "add", P, "--type", args["type"]]; set_opt(); opt("--name", "name")
            opt("--params", "params", j); opt("--blend", "blend"); opt("--opacity", "opacity")
            opt("--mask", "mask", j); opt("--index", "index")
        elif name == "layer_update":
            A = ["layer", "update", P, args["layer_id"]]; set_opt(); opt("--params", "params", j)
            opt("--name", "name"); opt("--opacity", "opacity"); opt("--blend", "blend")
            if args.get("enabled") is not None:
                A += ["--enabled", "true" if args["enabled"] else "false"]
            if "mask" in args:
                A += ["--mask", "none" if args["mask"] is None else j(args["mask"])]
        elif name == "layer_remove":
            A = ["layer", "remove", P, args["layer_id"]]; set_opt()
        elif name == "layer_move":
            A = ["layer", "move", P, args["layer_id"], "--to", str(args["to"])]; set_opt()
        elif name == "mask_set":
            A = ["mask-set", P, args["layer_id"], "--mask", "none" if args.get("mask") is None else j(args["mask"])]
            set_opt()
        elif name == "palette_get":
            A = ["palette", "get", P]; set_opt()
        elif name == "palette_set":
            A = ["palette", "set", P, "--material", args["material"], "--role", args["role"],
                 "--color", args["color"]]; set_opt()
        elif name == "palette_tint":
            A = ["palette", "tint", P, "--material", args["material"], "--color", args["color"]]; set_opt()
        elif name == "lineart_generate":
            A = ["lineart", "generate", P]; set_opt(); opt("--angle", "angle")
        elif name == "lineart_list":
            A = ["lineart", "list", P, "--limit", str(args.get("limit") or 100)]; set_opt(); opt("--kind", "kind")
            opt("--offset", "offset")
        elif name == "lineart_edit":
            A = ["lineart", "edit", P, "--stroke", ",".join(args["stroke_ids"])]; set_opt()
            if args.get("enabled") is not None:
                A += ["--enabled", "true" if args["enabled"] else "false"]
            opt("--width", "width")
        elif name == "material_apply":
            A = ["material", "apply", args["name"], P]; set_opt()
            if args.get("materials"):
                A += ["--material", ",".join(args["materials"])]
        elif name == "material_save":
            A = ["material", "save-from", P, "--material", args["material"], "--as", args["as_name"]]
            set_opt(); opt("--group", "group"); opt("--label", "label"); opt("--description", "description")
            if args.get("force"):
                A.append("--force")
        elif name == "smart_save":
            A = ["smart", "save-from", P, "--as", args["as_name"]]
            set_opt(); opt("--label", "label"); opt("--description", "description")
            if args.get("keep_uv"):
                A.append("--keep-uv")
            if args.get("force"):
                A.append("--force")
        elif name == "smart_apply":
            A = ["smart", "apply", args["name"], P]; set_opt(); opt("--scale", "scale")
            if args.get("map"):
                A += ["--map", ",".join(f"{k}={v}" for k, v in args["map"].items())]
            if args.get("to"):
                A += ["--to", ",".join(args["to"])]
            if args.get("keep_style"):
                A.append("--keep-style")
        elif name == "smart_regen":
            A = ["smart", "regen", P]; set_opt()
            if args.get("layers"):
                A += ["--layer", ",".join(args["layers"])]
        elif name == "pattern_get":
            A = ["pattern", "get", P]; set_opt()
        elif name == "pattern_set":
            A = ["pattern", "set", P, "--material", args["material"], "--type", args["type"]]; set_opt()
            opt("--params", "params", j)
        elif name == "region_list":
            A = ["region", "list", P]; set_opt(); opt("--material", "material"); opt("--limit", "limit")
        elif name == "region_update":
            A = ["region", "update", P, ",".join(args["region_ids"])]; set_opt()
            opt("--color", "color"); opt("--role", "role"); opt("--merge-into", "merge_into")
            if args.get("clear"):
                A.append("--clear")
        elif name == "paint_strokes":
            A = ["paint", P, "--strokes", j(args["strokes"])]; set_opt()
            opt("--layer", "layer_id"); opt("--name", "name"); opt("--carve", "carve_layer"); opt("--brush", "brush")
            if args.get("clear"):
                A.append("--clear")
        elif name == "brush_list":
            A = ["brush", "list", P]
        elif name == "camera_solve":
            A = ["camera", "solve", P, "--image", args["image"], "--pairs", j(args["pairs"])]; opt("--name", "name")
        elif name == "camera_list":
            A = ["camera", "list", P]
        elif name == "crack_brush_list":
            A = ["crack", "brushes", P]
        elif name == "crack_add":
            A = ["crack", "add", P, "--lines", j(args["lines"])]; set_opt()
            opt("--camera", "camera"); opt("--res", "res"); opt("--layer", "layer_id")
            opt("--material", "material"); opt("--level", "level")
            for k, flag in (("new_layer", "--new"), ("clear", "--clear")):
                if args.get(k):
                    A.append(flag)
        elif name == "crack_list":
            A = ["crack", "list", P]; set_opt()
        elif name == "crack_remove":
            A = ["crack", "remove", P, ",".join(args["ids"])]; set_opt(); opt("--layer", "layer_id")
        elif name == "crack_level":
            A = ["crack", "level", P, args["level"]]; set_opt(); opt("--layer", "layer_id")
        elif name == "look_list":
            A = ["look", "list"]
        elif name == "look_apply":
            A = ["look", "apply", P, args["name"]]; set_opt(); opt("--only", "only")
        elif name == "basecolor_import":
            A = ["basecolor", "import", P, args["image"]]; set_opt()
            opt("--material", "material"); opt("--opacity", "opacity"); opt("--index", "index")
            if args.get("flip_v"):
                A.append("--flip-v")
        elif name == "pbr_import":
            A = ["pbr", "import", P]; set_opt()
            for k in ("dir", "albedo", "ao", "height", "normal", "roughness", "metallic", "strength", "material",
                      "texture", "projection", "tile", "slot", "only"):
                opt("--" + k, k)
            opt("--normal-format", "normal_format"); opt("--index", "index")
            for k in ("flip_v", "keep_base", "keep_pattern_ink", "no_layers"):
                if args.get(k):
                    A.append("--" + k.replace("_", "-"))
            if not any(args.get(k) for k in ("dir", "albedo", "ao", "height", "normal", "roughness", "metallic",
                                              "texture")):
                raise ToolError("give texture, dir or at least one map")
        elif name == "pbr_maps":
            A = ["pbr", "maps", P]; set_opt(); opt("--slot", "slot")
        elif name == "light_bake":
            A = ["light", "bake", P, args["layer_id"]]; set_opt()
        elif name == "style_get":
            A = ["style", "get", P]
        elif name == "style_set":
            A = ["style", "set", P] + [f"{k}={v}" for k, v in (args.get("knobs") or {}).items()]
            opt("--preset", "preset")
        elif name == "shader_get":
            A = ["shader", "get", P]
        elif name == "shader_set":
            vals = args.get("values") or {}
            if not vals:
                raise ToolError("values is empty")
            A = ["shader", "set", P] + [f"{k}={v}" for k, v in vals.items()]
        elif name in ("export_web", "export_unity"):
            A = ["export", name.split("_")[1], P]; opt("--out", "out")
            if name == "export_unity":
                opt("--target", "target"); opt("--unity", "unity"); opt("--id", "id")
                if args.get("force"):
                    A.append("--force")
        elif name == "unity_link":
            A = ["unity", "link", P]; opt("--unity", "unity"); opt("--id", "id")
            if args.get("force"):
                A.append("--force")
        elif name == "unity_targets":
            A = ["unity", "targets", P]
        elif name == "evaluate":
            A = ["evaluate", P]; set_opt()
        elif name == "render_preview":
            A = ["preview", P]; set_opt()
            if args.get("cameras"):
                A += ["--camera", ",".join(args["cameras"])]
            opt("--light", "light"); opt("--channel", "channel"); opt("--overlay", "overlay")
            opt("--size", "size")
            if args.get("with_uv"):
                A.append("--with-uv")
            res = self.hp(A)
            return res, res.get("image") if res.get("ok") else None
        elif name == "inspect_point":
            A = ["inspect", P]; set_opt()
            if args.get("uv"):
                A += ["--uv", ",".join(map(str, args["uv"]))]
            elif args.get("pos"):
                A += [f"--pos={','.join(map(str, args['pos']))}"]
            elif args.get("screen"):
                A += ["--screen", ",".join(map(str, args["screen"]))]
                opt("--camera", "camera"); opt("--res", "res")
            if args.get("layers"):
                A.append("--layers")
        elif name == "history_list":
            A = ["history", P]; set_opt()
        elif name == "history_undo":
            A = ["undo", P]; set_opt(); opt("--steps", "steps")
        elif name == "request_lock":
            A = ["request-lock", P]; set_opt(); opt("--note", "note")
        else:
            raise ToolError(f"unknown tool '{name}'")
        res = self.hp(A)
        img = None
        if name in WRITE_TOOLS and args.get("preview") and res.get("ok"):
            pv = ["preview", P, "--size", "384"] + (["--set", args["set"]] if args.get("set") else [])
            pr = self.hp(pv)
            img = pr.get("image") if pr.get("ok") else None
            if not pr.get("ok"):
                res["preview_error"] = pr
        return res, img

    # ------------------------------------------------------------------ resources
    def resources(self):
        if not self.project:
            return []
        out = [{"uri": "hp://project/status", "name": "project status", "mimeType": "application/json"}]
        st = self.hp(["status", self.project])
        for s in st.get("sets", []):
            out.append({"uri": f"hp://project/stack/{s['name']}", "name": f"layer stack '{s['name']}'",
                        "mimeType": "application/json"})
            out.append({"uri": f"hp://project/lineart/{s['name']}", "name": f"ink and regions '{s['name']}'",
                        "mimeType": "application/json"})
        return out

    def read_resource(self, uri):
        if not self.project:
            raise ToolError("no project is open")
        root = Path(self.project)
        if uri == "hp://project/status":
            return json.dumps(self.hp(["status", self.project]), ensure_ascii=False, indent=1)
        for prefix, files in (("hp://project/stack/", ["stack.json"]),
                              ("hp://project/lineart/", ["lineart.json", "regions.json"])):
            if uri.startswith(prefix):
                name = uri[len(prefix):]
                if "/" in name or name in ("", ".", ".."):
                    break
                data = {}
                for f in files:
                    fp = root / "sets" / name / f
                    if fp.exists():
                        data[f] = json.loads(fp.read_text(encoding="utf-8"))
                if not data:
                    raise ToolError(f"nothing at {uri}")
                return json.dumps(data, ensure_ascii=False, indent=1)
        raise ToolError(f"unknown resource {uri}")

    # ------------------------------------------------------------------ protocol
    def handle(self, msg):
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            v = params.get("protocolVersion")
            return {"protocolVersion": v if v in PROTOCOLS else PROTOCOLS[0],
                    "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False},
                                     "prompts": {"listChanged": False}},
                    "serverInfo": {"name": "handpaint", "version": VERSION},
                    "instructions": ("HandPaint paints stylized hand-painted textures. Usual order: project_create "
                                     "or project_open, bake_maps, stack_init, lineart_generate, then style_set, "
                                     "pattern_set, region_update, layer_update and paint_strokes, checking with "
                                     "render_preview. Use preview: true on edits to see the result. Only the artist "
                                     "locks a material; call request_lock when the look is ready. To make a material "
                                     "from a picture: material_guide topic reference, then reference_analyze, "
                                     "reference_draft, reference_compare in a loop, smart_save.")}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s in TOOLS]}
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            try:
                if not isinstance(args, dict):
                    raise ToolError("bad_arguments: arguments must be an object")
                schema = TOOL_SCHEMAS.get(name)
                if schema is None:
                    raise ToolError(f"unknown_tool: no tool '{name}' (see tools/list)")
                problems = check_args(args, schema)
                if problems:
                    raise ToolError("bad_arguments: " + "; ".join(problems))
                try:
                    res, img = self.call(name, args)
                except KeyError as e:   # a field the schema did not mark required but this call needs
                    raise ToolError(f"bad_arguments: '{e.args[0]}' is needed for {name}") from None
            except ToolError as e:
                return {"content": [{"type": "text", "text": str(e)}], "isError": True}
            # compact JSON: results go into the agent's context
            content = [{"type": "text", "text": json.dumps(res, ensure_ascii=False, separators=(",", ":"))}]
            if img and Path(img).exists():
                content.append({"type": "image", "mimeType": "image/png",
                                "data": base64.b64encode(Path(img).read_bytes()).decode()})
            return {"content": content, "isError": not res.get("ok", False)}
        if method == "prompts/list":
            return {"prompts": [{"name": n, "description": d, "arguments": [{"name": a, "required": True} for a in args_]}
                                for n, (d, args_, _f) in PROMPTS.items()]}
        if method == "prompts/get":
            n = params.get("name")
            if n not in PROMPTS:
                raise RpcError(-32602, f"unknown prompt {n}")
            d, args_, f = PROMPTS[n]
            a = params.get("arguments") or {}
            head = "\n".join(f"{k}: {a.get(k, '')}" for k in args_)
            body = (ROOT / "docs" / "agent" / f).read_text(encoding="utf-8") if (ROOT / "docs" / "agent" / f).is_file() else ""
            return {"description": d, "messages": [{"role": "user", "content": {"type": "text",
                    "text": f"{d}.\n{head}\n\nFollow this HandPaint guide:\n\n{body}"}}]}
        if method == "resources/list":
            return {"resources": self.resources()}
        if method == "resources/templates/list":
            return {"resourceTemplates": [
                {"uriTemplate": "hp://project/stack/{set}", "name": "layer stack of a set", "mimeType": "application/json"},
                {"uriTemplate": "hp://project/lineart/{set}", "name": "ink strokes and regions of a set",
                 "mimeType": "application/json"}]}
        if method == "resources/read":
            uri = params.get("uri", "")
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": self.read_resource(uri)}]}
        raise RpcError(-32601, f"method not found: {method}")


def guide_text(topic: str) -> str:
    """docs/agent/*.md shipped with the tool: the workflow an agent follows."""
    f = ROOT / "docs" / "agent" / {"workflow": "stylized_material_workflow.md", "reference": "material_from_reference.md",
                                   "presets": "stylized_presets.md"}.get(topic, "stylized_material_workflow.md")
    return f.read_text(encoding="utf-8") if f.is_file() else f"(guide {f.name} is missing in this install)"


PROMPTS = {
    "material_from_reference": ("Make a smart material from a reference picture",
                                ["image_path", "material"], "material_from_reference.md"),
    "stylized_material": ("Paint a stylized material the HandPaint way (layer by layer)", ["material"],
                          "stylized_material_workflow.md"),
}


def _stack_images(paths):
    from PIL import Image
    import tempfile
    ims = [Image.open(p).convert("RGB") for p in paths if p and Path(p).exists()]
    if not ims:
        return None
    W = max(i.width for i in ims)
    out = Image.new("RGB", (W, sum(i.height for i in ims)), (40, 40, 40))
    y = 0
    for i in ims:
        out.paste(i, (0, y))
        y += i.height
    f = Path(tempfile.mkdtemp(prefix="hp_cmp_")) / "compare.png"
    out.save(f)
    return str(f)


class ToolError(Exception):
    pass


TOOL_SCHEMAS = {n: s for n, _, s in TOOLS}
_PY_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool,
             "array": list, "object": dict, "null": type(None)}


def _type_ok(v, t) -> bool:
    ts = t if isinstance(t, list) else [t]
    for x in ts:
        py = _PY_TYPES.get(x)
        if py is None:
            return True
        if x in ("integer", "number") and isinstance(v, bool):
            continue
        if isinstance(v, py):
            return True
    return False


def check_args(args: dict, schema: dict, where: str = "") -> list:
    """The small part of JSON Schema the tool list uses: required, type, enum, minimum, maximum, items."""
    out = []
    props = schema.get("properties") or {}
    for k in schema.get("required") or []:
        if args.get(k) is None:
            out.append(f"'{where}{k}' is required")
    for k, v in args.items():
        sp = props.get(k)
        if sp is None:
            if props and not where:       # top level only: nested objects may carry extra fields
                out.append(f"unknown argument '{k}'")
            continue
        out += _check_value(v, sp, f"{where}{k}")
    return out


def _check_value(v, sp, path):
    if v is None:
        return []
    if "type" in sp and not _type_ok(v, sp["type"]):
        return [f"'{path}' should be {sp['type']}, got {type(v).__name__}"]
    out = []
    if "enum" in sp and v not in sp["enum"]:
        out.append(f"'{path}' must be one of {sp['enum']}")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in sp and v < sp["minimum"]:
            out.append(f"'{path}' must be at least {sp['minimum']}")
        if "maximum" in sp and v > sp["maximum"]:
            out.append(f"'{path}' must be at most {sp['maximum']}")
    if isinstance(v, list) and isinstance(sp.get("items"), dict):
        for i, x in enumerate(v[:2000]):
            out += _check_value(x, sp["items"], f"{path}[{i}]")
            if len(out) > 8:
                break
    if isinstance(v, dict) and sp.get("type") == "object" and sp.get("properties"):
        out += check_args(v, sp, f"{path}.")
    return out


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def serve(default_project=None, stdin=None, stdout=None):
    srv = Server(default_project)
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                  "error": {"code": -32700, "message": "parse error"}}) + "\n")
            out.flush()
            continue
        if "id" not in msg:  # notification
            continue
        try:
            result = srv.handle(msg)
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        except RpcError as e:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": e.code, "message": str(e)}}
        except ToolError as e:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32602, "message": str(e)}}
        except Exception as e:  # keep serving
            reply = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        out.write(json.dumps(reply, ensure_ascii=False) + "\n")
        out.flush()
