# Trial: stylized chiselled rock layers (01/01/2027)

Not part of HandPaint, nothing imports it. numpy + Pillow only, paths point at the trial machine.
Prototypes behind the upgrade plan: plane map and plane light (`proto.py`, `layers.py` a_), chisel facets with cracks (c_),
coloured strokes along the face (b_), bevel highlight (d_), grooves (e_), grain (f_).

Order: `block.py`, `maps.py`, `runs.py M one` (column rock made here); `davat.py`, `runs.py D view4` (chamfered rock);
`ton.py` and `stat.py` measure, `figs.py` and `alphas.py` draw the pictures.

Known gaps: strokes are seeded from texels, so they move with the texture size; round light blobs at corners with many
short edges; not run in HandPaint or Unity.
