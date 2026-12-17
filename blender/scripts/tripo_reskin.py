"""Put a Tripo-generated, Tripo-rigged (Mixamo spec) body on a game character.

The game contract is kept: node names (<name>, <name>_rig, <name>_body, WEAPON_*/HELD_*), the 20-bone rig
(root, hips, spine, chest, neck, head, shoulder/upper_arm/forearm/hand.L/R, thigh/shin/foot.L/R), every animation
of the old character (retargeted onto the new body), and the weapon meshes (moved onto the new hands).

blender -b --factory-startup -P tripo_reskin.py -- <name> <rigged.glb> [--height 1.80] [--tex 1024]
        [--no-weapons] [--preview]

Input:  assets/characters_orig/<name>.gltf (the procedural character, copied there whenever
                                           assets/characters/<name>.gltf is not a Tripo one yet;
                                           source of rig, animations and weapons)
        blender/tripo/<rigged.glb>     (Tripo text_to_model -> rig_model spec=mixamo -> export glb)
Output: assets/characters/<name>.gltf (+.bin; textures <name>_tripo_*.jpg in assets/textures/)
        renders/previews/char_<name>_tripo.png (with --preview)
"""
import math
import os
import re
import sys

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opt(flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


NAME = argv[0]
GLB = argv[1] if os.path.isabs(argv[1]) else os.path.join(PROJECT, "blender", "tripo", argv[1])
HEIGHT = float(opt("--height", "0")) or None
TEX = int(opt("--tex", "1024"))
OUT_DIR = os.path.join(PROJECT, "assets", "characters")

BONES = ["root", "hips", "spine", "chest", "neck", "head",
         "shoulder.L", "upper_arm.L", "forearm.L", "hand.L", "shoulder.R", "upper_arm.R", "forearm.R", "hand.R",
         "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R"]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24


def import_gltf(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    # the importer adds an unlinked Icosphere as bone display shape
    for o in list(new):
        if o.name.startswith("Icosphere") and o.type == "MESH" and o.parent is None and not o.modifiers:
            new.remove(o)
            bpy.data.objects.remove(o, do_unlink=True)
    return new


def select_only(objs, active=None):
    bpy.ops.object.mode_set(mode="OBJECT") if bpy.context.object and bpy.context.object.mode != "OBJECT" else None
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or (objs[0] if objs else None)


# ---------------------------------------------------------------- 1. the current character (rig, anims, weapons)
actions_before = set(bpy.data.actions)
ORIG_DIR = os.path.join(PROJECT, "assets", "characters_orig")   # .gdignore'd copy of the pre-Tripo character
cur = os.path.join(OUT_DIR, f"{NAME}.gltf")
fresh = f'"{NAME}_tripo"' not in open(cur, encoding="utf-8").read()   # build_characters.py output, not ours
if fresh or not os.path.exists(os.path.join(ORIG_DIR, f"{NAME}.gltf")):
    import shutil
    os.makedirs(ORIG_DIR, exist_ok=True)
    open(os.path.join(ORIG_DIR, ".gdignore"), "w").close()
    for ext in (".gltf", ".bin"):
        shutil.copy2(os.path.join(OUT_DIR, NAME + ext), os.path.join(ORIG_DIR, NAME + ext))
old_objs = import_gltf(os.path.join(ORIG_DIR, f"{NAME}.gltf"))
src = next(o for o in old_objs if o.type == "ARMATURE")
src_root = bpy.data.objects[NAME]
src_body = bpy.data.objects[f"{NAME}_body"]
src_actions = [a for a in bpy.data.actions if a not in actions_before]
src.name, src_root.name, src_body.name = "SRC_rig", "SRC_root", "SRC_body"
for a in src_actions:
    a.name = "SRC_" + a.name
if src.animation_data:
    src.animation_data.action = None
for pb in src.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
bpy.context.view_layer.update()
assert src.matrix_world == Matrix.Identity(4), "old rig is expected at the origin"
src_rest = {b.name: b.matrix_local.copy() for b in src.data.bones}
if HEIGHT is None:
    HEIGHT = max((src_body.matrix_world @ v.co).z for v in src_body.data.vertices)
held = [o for o in old_objs if o.type == "MESH" and re.match(r"^(WEAPON|HELD)_", o.name)]
print("SRC", NAME, "height", round(HEIGHT, 3), "actions", [a.name for a in src_actions], "held", [o.name for o in held])

# ---------------------------------------------------------------- 2. the Tripo body
new_objs = import_gltf(GLB)
tgt = next(o for o in new_objs if o.type == "ARMATURE")
bodies = [o for o in new_objs if o.type == "MESH"]
for a in [a for a in bpy.data.actions if a not in actions_before and a not in src_actions]:
    bpy.data.actions.remove(a)
# bake object transforms into data so everything lives in one space with identity matrices
for o in [tgt] + bodies:
    mw = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = mw
select_only([tgt] + bodies, tgt)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in bodies:
    o.parent = tgt
    o.matrix_parent_inverse = Matrix.Identity(4)
    for m in o.modifiers:
        if m.type == "ARMATURE":
            m.object = tgt
if len(bodies) > 1:
    select_only(bodies, bodies[0])
    bpy.ops.object.join()
    bodies = [bodies[0]]
body = bodies[0]

# ---- map Mixamo bones onto the game's 20 bones
def key(n):
    return re.sub(r"^mixamorig\d*[:_]?", "", n).lower()


tb = {key(b.name): b.name for b in tgt.data.bones}
spines = sorted([k for k in tb if re.fullmatch(r"spine\d*", k)], key=lambda k: int(k[5:] or 0))
primary = {"hips": "hips", spines[0]: "spine", spines[-1]: "chest", "neck": "neck", "head": "head"}
for side, s in (("left", "L"), ("right", "R")):
    primary.update({f"{side}shoulder": f"shoulder.{s}", f"{side}arm": f"upper_arm.{s}", f"{side}forearm": f"forearm.{s}",
                    f"{side}hand": f"hand.{s}", f"{side}upleg": f"thigh.{s}", f"{side}leg": f"shin.{s}",
                    f"{side}foot": f"foot.{s}"})
missing = [k for k in primary if k not in tb]
assert not missing, f"Tripo rig lacks bones {missing}"
prim_src = {tb[k]: v for k, v in primary.items()}          # tripo bone name -> game bone name


def owner(bone):
    """Game bone that absorbs a Tripo bone (itself if primary, else the nearest primary ancestor)."""
    b = bone
    while b is not None and b.name not in prim_src:
        b = b.parent
    return prim_src[b.name] if b else "hips"


absorb = {b.name: owner(b) for b in tgt.data.bones}
# remember useful end points before bones disappear
P = {b.name: (b.head_local.copy(), b.tail_local.copy()) for b in tgt.data.bones}
toe_end = {s: next((P[n][1] for n in P if key(n) in (f"{side}toe_end", f"{side}toebase")), None)
           for side, s in (("left", "L"), ("right", "R"))}
head_top = next((P[n][1] for n in P if key(n) == "headtop_end"), None)

# vertex groups: merge absorbed bones into their owners
for vg in list(body.vertex_groups):
    if vg.name not in absorb:
        continue
    dst_name = absorb[vg.name]
    if vg.name in prim_src:
        continue
    dst = body.vertex_groups.get(dst_name) or body.vertex_groups.get(next(k for k, v in prim_src.items() if v == dst_name))
    idx = vg.index
    for v in body.data.vertices:
        for g in v.groups:
            if g.group == idx and g.weight > 0:
                dst.add([v.index], g.weight, "ADD")
    body.vertex_groups.remove(vg)
for vg in body.vertex_groups:
    if vg.name in prim_src:
        vg.name = prim_src[vg.name]

# ---- orientation, scale, placement: face Blender -Y like the game rig, feet on the ground, given height
toes = [v for v in toe_end.values() if v is not None]
fwd = Vector((0, 0, 0))
for side in ("left", "right"):
    foot = P[tb[f"{side}foot"]][0]
    tip = toe_end["L" if side == "left" else "R"] or P[tb[f"{side}foot"]][1]
    fwd += tip - foot
fwd.z = 0
yaw = math.atan2(fwd.y, fwd.x) - math.atan2(-1.0, 0.0)
yaw = round(yaw / (math.pi / 2)) * (math.pi / 2)        # Tripo bodies face an axis; toes splay a little
R = Matrix.Rotation(-yaw, 4, "Z")
vz = [(R @ v.co) for v in body.data.vertices]
zmin, zmax = min(v.z for v in vz), max(v.z for v in vz)
scale = HEIGHT / (zmax - zmin)
hips_head = R @ P[tb["hips"]][0]
T = Matrix.Diagonal((scale, scale, scale, 1.0)) @ Matrix.Translation((-hips_head.x, -hips_head.y, -zmin)) @ R
print("TRIPO fwd", tuple(round(x, 3) for x in fwd), "yaw", round(math.degrees(yaw), 1), "scale", round(scale, 4))
body.data.transform(T)
tgt.data.transform(T)
P = {n: (T @ h, T @ t) for n, (h, t) in P.items()}
toe_end = {s: (T @ v if v is not None else None) for s, v in toe_end.items()}
head_top = T @ head_top if head_top is not None else None

# ---- edit bones: keep the 20, rename, re-parent, fix ends, add root
select_only([tgt], tgt)
bpy.ops.object.mode_set(mode="EDIT")
eb = tgt.data.edit_bones
for b in eb:
    b.use_connect = False
keep = {n: g for n, g in prim_src.items()}
for b in list(eb):
    if b.name in keep:
        p = b.parent
        while p is not None and p.name not in keep:
            p = p.parent
        b.parent = p
for b in list(eb):
    if b.name not in keep:
        eb.remove(b)
for b in eb:
    b.name = keep[b.name]
for s in ("L", "R"):
    if toe_end[s] is not None:
        eb[f"foot.{s}"].tail = toe_end[s]
if head_top is not None:
    eb["head"].tail = head_top
eb["spine"].tail = eb["chest"].head
root = eb.new("root")
root.head = Vector((0, 0, 0))
root.tail = Vector((0, 0, eb["hips"].head.z))
eb["hips"].parent = root
bpy.ops.object.mode_set(mode="OBJECT")
for b in tgt.data.bones:
    b.use_deform = b.name != "root"
assert set(b.name for b in tgt.data.bones) == set(BONES), sorted(b.name for b in tgt.data.bones)

# ---- re-pose the new rest so arms (and legs) point where the game rig's do, then apply it as the rest pose
select_only([tgt], tgt)
bpy.ops.object.mode_set(mode="POSE")


def bone_dir(m):
    return (m.to_3x3() @ Vector((0, 1, 0))).normalized()


def aim(pb, want):
    bpy.context.view_layer.update()
    m = pb.matrix.copy()
    q = bone_dir(m).rotation_difference(want)
    h = m.translation.copy()
    pb.matrix = Matrix.Translation(h) @ q.to_matrix().to_4x4() @ Matrix.Translation(-h) @ m
    bpy.context.view_layer.update()


keep_rot = {}
for s in ("L", "R"):
    keep_rot[f"foot.{s}"] = tgt.pose.bones[f"foot.{s}"].matrix.to_quaternion()
for n in ("upper_arm", "forearm", "hand", "thigh", "shin"):
    for s in ("L", "R"):
        b = f"{n}.{s}"
        aim(tgt.pose.bones[b], bone_dir(src_rest[b]))
for b, q in keep_rot.items():          # feet stay flat on the ground
    pb = tgt.pose.bones[b]
    bpy.context.view_layer.update()
    pb.matrix = Matrix.Translation(pb.matrix.translation) @ q.to_matrix().to_4x4()
bpy.context.view_layer.update()
bpy.ops.object.mode_set(mode="OBJECT")
select_only([body], body)
mod = next(m for m in body.modifiers if m.type == "ARMATURE")
bpy.ops.object.modifier_apply(modifier=mod.name)
select_only([tgt], tgt)
bpy.ops.object.mode_set(mode="POSE")
bpy.ops.pose.armature_apply(selected=False)
bpy.ops.object.mode_set(mode="OBJECT")
m = body.modifiers.new("Armature", "ARMATURE")
m.object = tgt
tgt_rest = {b.name: b.matrix_local.copy() for b in tgt.data.bones}
body.name = f"{NAME}_body"
body.data.name = f"{NAME}_body"

# ---------------------------------------------------------------- 3. retarget every animation
# Same bone names, both rigs face -Y and stand upright; a bone's armature-space rotation change from its rest
# is copied 1:1 (delta = R_src_pose * R_src_rest^-1; R_tgt_pose = delta * R_tgt_rest). Root/hips translation is
# scaled by the hip-height ratio so steps keep their length relative to the legs.
hip_ratio = tgt_rest["hips"].translation.z / src_rest["hips"].translation.z
order = [b for b in BONES]
parent = {b.name: (b.parent.name if b.parent else None) for b in tgt.data.bones}
rel = {b: (tgt_rest[parent[b]].inverted() @ tgt_rest[b] if parent[b] else tgt_rest[b]) for b in order}
qs_rest = {b: src_rest[b].to_quaternion() for b in order}
qt_rest = {b: tgt_rest[b].to_quaternion() for b in order}
tgt.animation_data_create()
for pb in tgt.pose.bones:
    pb.rotation_mode = "QUATERNION"
made = []
for act in src_actions:
    anim = act.name[4:]
    src.animation_data.action = act
    if getattr(src.animation_data, "action_slot", None) is None and hasattr(act, "slots") and len(act.slots):
        src.animation_data.action_slot = act.slots[0]
    f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
    new = bpy.data.actions.new(anim)
    tgt.animation_data.action = new
    prev = {}
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        M = {}
        for b in order:
            ms = src.pose.bones[b].matrix
            rot = (ms.to_quaternion() @ qs_rest[b].inverted()) @ qt_rest[b]
            if parent[b] is None or b == "hips":
                pos = ms.translation * hip_ratio
            else:
                pos = (M[parent[b]] @ rel[b]).translation
            M[b] = Matrix.Translation(pos) @ rot.to_matrix().to_4x4()
            base = (M[parent[b]] @ rel[b]) if parent[b] else tgt_rest[b]
            basis = base.inverted() @ M[b]
            q = basis.to_quaternion()
            if b in prev and prev[b].dot(q) < 0:
                q.negate()
            prev[b] = q
            pb = tgt.pose.bones[b]
            pb.rotation_quaternion = q
            pb.keyframe_insert("rotation_quaternion", frame=f, group=b)
            if parent[b] is None or b == "hips":
                pb.location = basis.translation
                pb.keyframe_insert("location", frame=f, group=b)
        if anim == "idle" and f == f0:
            idle_pose = dict(M)          # armature-space bone matrices of the first idle frame (props)
    track = tgt.animation_data.nla_tracks.new()
    track.name = anim
    track.strips.new(anim, f0, new)
    tgt.animation_data.action = None
    made.append((anim, f1 - f0))
print("RETARGETED", made)
idle_pose = globals().get("idle_pose", {})
for pb in tgt.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)

# ---------------------------------------------------------------- 4. weapons / held props onto the new hands
def dominant_group(o):
    tot = {}
    for v in o.data.vertices:
        for g in v.groups:
            tot[g.group] = tot.get(g.group, 0.0) + g.weight
    return o.vertex_groups[max(tot, key=tot.get)].name


for o in held:
    mw = o.matrix_world.copy()
    o.parent = None
    o.data.transform(mw)
    o.matrix_world = Matrix.Identity(4)
    b = dominant_group(o)
    # rotation deltas are copied in armature space, so the prop keeps its rest orientation and only
    # follows the bone's head (grip) to its new place
    o.data.transform(Matrix.Translation(tgt_rest[b].translation - src_rest[b].translation))
    o.parent = tgt
    for mm in o.modifiers:
        if mm.type == "ARMATURE":
            mm.object = tgt
    print("HELD", o.name, "on", b)

# ---- replace props with Tripo ones (blender/tripo/weapons.json), fitted onto the old prop:
# long items (swords, axes, polearms, staves): Tripo prop stands on +Z (tip/head up), width/edge along +X;
#   it gets the old prop's length, axis, tip direction and the grip at the same fraction of the length.
# shields: Tripo front faces -Y, top +Z; matched to the old shield's centre, outward normal, size, world-up.
import json
import numpy as np

WCFG = json.load(open(os.path.join(PROJECT, "blender", "tripo", "weapons.json"), encoding="utf-8")).get(NAME, {})
if "--no-weapons" in argv:
    WCFG = {}


def verts_np(o):
    a = np.empty(len(o.data.vertices) * 3)
    o.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


def pca(P):
    c = P.mean(0)
    w, v = np.linalg.eigh(np.cov((P - c).T))
    order = np.argsort(w)[::-1]
    return c, [Vector(v[:, i]) for i in order]


def elongation(P):
    w = np.sort(np.linalg.eigvalsh(np.cov((P - P.mean(0)).T)))[::-1]
    return float(np.sqrt(w[0] / max(w[1], 1e-12)))


def skew(P, axis, sel):
    t = P[sel] @ np.array(axis)
    return float(((t - t.mean()) ** 3).mean())


def drop_flat_cards(n, long_prop=False):
    """Tripo sometimes adds a flat backdrop card (a few big triangles) to a thin prop: delete loose parts that
    are flat and hold under 2% of the vertices. For a long thin prop (pole) also every wide flat sheet part."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(n.data)
    seen, parts = set(), []
    for v in bm.verts:
        if v in seen:
            continue
        stack, part = [v], []
        seen.add(v)
        while stack:
            x = stack.pop()
            part.append(x)
            for e in x.link_edges:
                y = e.other_vert(x)
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        parts.append(part)
    kill = []
    allP = np.array([tuple(v.co) for v in bm.verts])
    size = float(np.ptp(allP, 0).max())
    if len(parts) > 1:
        for part in parts:
            if len(part) >= 0.02 * len(bm.verts) and not long_prop:
                continue
            P = np.array([tuple(v.co) for v in part])
            ext = np.sort(np.ptp(P, 0)) if len(P) > 1 else np.zeros(3)
            if long_prop and ext[1] > 0.06 * size:     # anything wider than a pole's cross-section
                kill += part
                continue
            if len(P) < 3 or np.linalg.svd(P - P.mean(0), compute_uv=False)[-1] < 1e-3 * max(np.ptp(P, 0).max(), 1e-9) * np.sqrt(len(P)):
                kill += part
    if long_prop and len(kill) < len(bm.verts):
        # keep only the parts on the pole's axis line
        ks = set(kill)
        rest = [part for part in parts if part[0] not in ks]
        R = np.array([tuple(v.co) for part in rest for v in part])
        c = R.mean(0)
        a = np.linalg.svd(R - c)[2][0]
        for part in rest:
            m = np.array([tuple(v.co) for v in part]).mean(0) - c
            if np.linalg.norm(m - a * (m @ a)) > 0.03 * size:
                kill += part
    if kill:
        bmesh.ops.delete(bm, geom=kill, context="VERTS")
        bm.to_mesh(n.data)
        print(f"prop {n.name}: dropped {len(kill)} flat-card vertices")
    bm.free()


def fit_prop(o, glb, bone, rot=(0, 0, 0)):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=glb)
    objs = [x for x in bpy.data.objects if x not in before]
    meshes = [x for x in objs if x.type == "MESH"]
    for x in meshes:
        mw = x.matrix_world.copy()
        x.parent = None
        x.data.transform(Matrix.Rotation(-math.pi / 2, 4, "Z") @ mw)   # Tripo props face +X; make the front -Y
        # optional fix for a prop Tripo did not stand up as asked ("rot": XYZ degrees in weapons.json)
        x.data.transform(Euler([math.radians(a) for a in rot], "XYZ").to_matrix().to_4x4())
        x.matrix_world = Matrix.Identity(4)
    for x in objs:
        if x not in meshes:
            bpy.data.objects.remove(x, do_unlink=True)
    if len(meshes) > 1:
        select_only(meshes, meshes[0])
        bpy.ops.object.join()
    n = meshes[0]
    drop_flat_cards(n, elongation(verts_np(o)) > 20)   # poles, not blades
    Pn = verts_np(n)
    if elongation(Pn) > 4:
        # a long prop Tripo did not stand up (e.g. a diagonal pole): turn its long axis onto +Z
        a = pca(Pn)[1][0]
        a = a if a.z >= 0 else -a
        if a.z < 0.94:
            n.data.transform(a.rotation_difference(Vector((0, 0, 1))).to_matrix().to_4x4())
            print(f"prop {o.name}: long axis stood up")
    Po, Pn = verts_np(o), verts_np(n)
    print(f"prop {o.name}: elongation {elongation(Po):.2f}")
    if "shield" in o.name.lower():
        c, ax = pca(Po)
        normal = ax[2]
        bmid = (tgt_rest[bone] @ Matrix.Translation((0, tgt.data.bones[bone].length * 0.5, 0))).translation
        lo, hi = Po.min(0), Po.max(0)
        cen = Vector((lo + hi) / 2)
        if normal.dot(cen - bmid) < 0:
            normal = -normal
        up = Vector((0, 0, 1)) - normal * normal.z
        up = up.normalized() if up.length > 1e-3 else ax[0]
        right = up.cross(normal)                     # with front=-Y, up=+Z: right = +X
        # old in-plane size
        to = Po - np.array(cen)
        size_o = max(np.abs(to @ np.array(up)).max(), np.abs(to @ np.array(right)).max()) * 2
        nlo, nhi = Pn.min(0), Pn.max(0)
        ncen = Vector((nlo + nhi) / 2)
        size_n = max(nhi[0] - nlo[0], nhi[2] - nlo[2])
        k = size_o / size_n
        R = Matrix((right, -normal, up)).transposed()   # columns: new X->right, new Y->-normal, new Z->up
        M = Matrix.Translation(cen) @ R.to_4x4() @ Matrix.Diagonal((k, k, k, 1)) @ Matrix.Translation(-ncen)
    elif elongation(Po) < 2.2:
        # compact held item (basket, bowl, book, purse, doll): in the rest pose it is turned with the hand, so it
        # is fitted in the first idle frame, where the character holds it upright: the new item (upright, front -Y)
        # takes the old one's box centre and size there, then goes back to the rest pose with the hand.
        D = idle_pose[bone] @ tgt_rest[bone].inverted() if bone in idle_pose else Matrix.Identity(4)
        Pi = Po @ np.array(D.to_3x3()).T + np.array(D.translation)
        lo_o, hi_o = Pi.min(0), Pi.max(0)
        lo, hi = Pn.min(0), Pn.max(0)
        k = float(np.mean((hi_o - lo_o) / np.maximum(hi - lo, 1e-6)))
        M = (D.inverted() @ Matrix.Translation(Vector((lo_o + hi_o) / 2)) @ Matrix.Diagonal((k, k, k, 1))
             @ Matrix.Translation(-Vector((lo + hi) / 2)))
    else:
        c, ax = pca(Po)
        a1 = ax[0]
        G = (tgt_rest[bone] @ Matrix.Translation((0, tgt.data.bones[bone].length * 0.5, 0))).translation
        t = Po @ np.array(a1)
        tmin, tmax, tg = t.min(), t.max(), float(np.array(G) @ np.array(a1))
        if abs(tmax - tg) < abs(tg - tmin):            # tip = the end farther from the grip
            a1 = -a1
            t, tmin, tmax, tg = -t, -tmax, -tmin, -tg
        f = min(max((tg - tmin) / (tmax - tmin), 0.0), 1.0)
        a2 = ax[1] - a1 * ax[1].dot(a1)
        a2.normalize()
        head_o = t > tmin + 0.7 * (tmax - tmin)
        zn = Pn[:, 2]
        nzmin, nzmax = zn.min(), zn.max()
        head_n = zn > nzmin + 0.7 * (nzmax - nzmin)
        so, sn = skew(Po, a2, head_o), skew(Pn, (1, 0, 0), head_n)
        if abs(so) > 1e-9 and abs(sn) > 1e-9 and (so > 0) != (sn > 0):
            a2 = -a2
        a3 = a1.cross(a2)
        k = (tmax - tmin) / (nzmax - nzmin)
        grip_n = Pn[np.abs(zn - (nzmin + f * (nzmax - nzmin))) < 0.06 * (nzmax - nzmin)]
        gx, gy = (grip_n[:, 0].mean(), grip_n[:, 1].mean()) if len(grip_n) else (0.0, 0.0)
        pivot_n = Vector((gx, gy, nzmin + f * (nzmax - nzmin)))
        # old axis line through the centroid; grip at fraction f
        line_c = Vector(c) - a1 * (Vector(c).dot(a1))
        pivot_o = line_c + a1 * (tmin + f * (tmax - tmin))
        R = Matrix((a2, a3, a1)).transposed()
        M = Matrix.Translation(pivot_o) @ R.to_4x4() @ Matrix.Diagonal((k, k, k, 1)) @ Matrix.Translation(-pivot_n)
    n.data.transform(M)
    wname = os.path.splitext(os.path.basename(glb))[0]
    for i, mat in enumerate(n.data.materials):
        mat.name = wname + (f"_{i}" if i else "")
        for nd in mat.node_tree.nodes:
            if nd.type == "TEX_IMAGE" and nd.image:
                low = nd.image.name.lower()
                kind = "basecolor" if ("base" in low or "color" in low) else "normal" if "normal" in low else "rm"
                nd.image.name = f"{wname}_{kind}"
                if nd.image.size[0] > 512:
                    nd.image.scale(512, 512)
    vg = n.vertex_groups.new(name=bone)
    vg.add(list(range(len(n.data.vertices))), 1.0, "REPLACE")
    n.parent = tgt
    mm = n.modifiers.new("Armature", "ARMATURE")
    mm.object = tgt
    old_name = o.name
    bpy.data.objects.remove(o, do_unlink=True)
    n.name = old_name
    n.data.name = old_name
    print("PROP", old_name, "<-", wname, "scale", round(k, 3), "faces", len(n.data.polygons))
    return n


for i, o in enumerate(list(held)):
    if o.name in WCFG:
        cfg = WCFG[o.name] if isinstance(WCFG[o.name], dict) else {"file": WCFG[o.name]}
        glb = os.path.join(PROJECT, "blender", "tripo", "weapons", cfg["file"] + ".glb")
        if os.path.exists(glb):
            held[i] = fit_prop(o, glb, dominant_group(o), cfg.get("rot", (0, 0, 0)))
        else:
            print("PROP missing", glb)

# ---------------------------------------------------------------- 5. clean up, materials, textures
def alive(o):
    try:
        return bool(o.name)
    except ReferenceError:
        return False


junk = {o.name for o in [src, src_root, src_body] + old_objs + new_objs
        if alive(o) and o not in held and o is not tgt and o is not body}
for n in junk:
    if n in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects[n], do_unlink=True)
for a in src_actions:
    bpy.data.actions.remove(a)
root_empty = bpy.data.objects.new(NAME, None)
scene.collection.objects.link(root_empty)
tgt.name = f"{NAME}_rig"
tgt.data.name = f"{NAME}_rig"
tgt.parent = root_empty
for i, mat in enumerate(body.data.materials):
    mat.name = f"{NAME}_tripo" + (f"_{i}" if i else "")
    for n in mat.node_tree.nodes:
        if n.type == "TEX_IMAGE" and n.image:
            im = n.image
            kind = "basecolor" if "base" in im.name.lower() or "color" in im.name.lower() else \
                   "normal" if "normal" in im.name.lower() else "rm"
            im.name = f"{NAME}_tripo_{kind}"
            if TEX and im.size[0] > TEX:
                im.scale(TEX, TEX)
nf = len(body.data.polygons)
print("BODY faces", nf, "verts", len(body.data.vertices))

# ---------------------------------------------------------------- 6. export
for o in scene.objects:
    o.select_set(False)
for o in [root_empty, tgt, body] + held:
    o.select_set(True)
bpy.context.view_layer.objects.active = root_empty
path = os.path.join(OUT_DIR, f"{NAME}.gltf")
bpy.ops.export_scene.gltf(filepath=path, export_format="GLTF_SEPARATE", export_texture_dir="../textures",
                          use_selection=True, export_apply=True, export_yup=True, export_image_format="AUTO",
                          export_animations=True, export_animation_mode="NLA_TRACKS", export_skins=True,
                          export_force_sampling=True, export_morph=False, export_extras=True)
print("EXPORTED", path)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(PROJECT, "blender", "tripo", f"{NAME}_reskin.blend"))

# ---------------------------------------------------------------- 7. preview strip
if "--preview" in argv:
    shots = [(a, fr) for a, fr in (("idle", 0), ("walk", 6), ("run", 4), ("attack", 10), ("work", 20), ("beg", 20), ("pray", 40), ("hit", 5), ("death", 30))
             if any(t.name == a for t in tgt.animation_data.nla_tracks)]
    scene.render.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x, scene.render.resolution_y = 420, 640
    world = bpy.data.worlds.new("W")
    world.use_nodes = True
    next(n for n in world.node_tree.nodes if n.type == "BACKGROUND").inputs[0].default_value = (0.25, 0.25, 0.27, 1)
    scene.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.5
    sun.rotation_euler = (math.radians(50), 0, math.radians(-30))
    scene.collection.objects.link(sun)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    h = HEIGHT
    cam.location = (h * 0.9, -h * 2.2, h * 0.62)
    d = Vector((0, 0, h * 0.5)) - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 50
    out = os.path.join(PROJECT, "renders", "previews")
    os.makedirs(out, exist_ok=True)
    files = []
    hand = [o for o in held if not o.name.startswith("WEAPON_shield")]
    for o in hand[1:]:
        o.hide_render = True
    for t in tgt.animation_data.nla_tracks:
        t.mute = True
    for a, fr in [("rest", 0)] + shots:
        for t in tgt.animation_data.nla_tracks:
            t.mute = t.name != a
        scene.frame_set(fr)
        scene.render.filepath = os.path.join(out, f"_tmp_{NAME}_{a}.png")
        bpy.ops.render.render(write_still=True)
        files.append(scene.render.filepath)
    print("PREVIEW_FILES", ";".join(files))
