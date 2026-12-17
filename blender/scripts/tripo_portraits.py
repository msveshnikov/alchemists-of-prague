"""Re-render the dialog/trade portraits (assets/ui/portraits/<name>.png) from the Tripo reskin .blend files.

Usage: blender -b --factory-startup -P tripo_portraits.py -- butcher guard market_woman merchant
Same framing as build_characters.py's char_<name>.png (idle, first frame, cobble ground, 960x720).
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_geo as G   # noqa: E402
import lib_render as R   # noqa: E402

names = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
for name in names:
    bpy.ops.wm.open_mainfile(filepath=os.path.join(G.PROJECT, "blender", "tripo", f"{name}_reskin.blend"))
    root = bpy.data.objects[name]
    col = bpy.data.collections.new("portrait")
    bpy.context.scene.collection.children.link(col)
    for o in [root] + list(G.descendants(root)):
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    arm = next(o for o in G.descendants(root) if o.type == "ARMATURE")
    for t in arm.animation_data.nla_tracks:
        t.mute = t.name != "idle"
    bpy.context.scene.frame_set(0)
    R.render_asset(root, out_name=f"_portrait_{name}", view=(0.45, -1.0, 0.18), fov=30)
    src = os.path.join(R.PREVIEW_DIR, f"_portrait_{name}.png")
    dst = os.path.join(G.PROJECT, "assets", "ui", "portraits", f"{name}.png")
    os.replace(src, dst)
    print("PORTRAIT", dst)
