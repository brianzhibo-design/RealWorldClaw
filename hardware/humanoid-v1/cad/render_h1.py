"""RWC-H1 渲染（Blender/Cycles）。读取 build/asm/*.stl 与 build/parts.json（由 h1.py 导出的真实模型和实例矩阵）。
    bvenv/bin/python render_h1.py <scene> [...] [--w 2400] [--samples 256] [--out renders]
每张图左下角加标注“由三维模型渲染，不是实物照片 · 设计稿，未实测”（由 label_h1.py 后处理加字）。
"""
import bpy, json, math, os, sys
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[1:]
W, SAMPLES, OUT, scenes = 2400, 256, "renders", []
i = 0
while i < len(argv):
    if argv[i] == "--w": W = int(argv[i + 1]); i += 2
    elif argv[i] == "--samples": SAMPLES = int(argv[i + 1]); i += 2
    elif argv[i] == "--out": OUT = argv[i + 1]; i += 2
    else: scenes.append(argv[i]); i += 1
META = json.load(open(os.path.join(HERE, "build", "parts.json")))
S = 0.001
COL = {  # 颜色, 金属度, 粗糙度, 倒角(mm)
    "body": ((0.72, 0.725, 0.72), 0.0, 0.42, 0.8),        # 浅暖灰 PETG
    "frame": ((0.055, 0.058, 0.062), 0.0, 0.5, 0.5),     # 石墨黑 PETG
    "accent": ((0.90, 0.30, 0.04), 0.0, 0.48, 0.4),      # 橙色：释放钮、示教键
    "accent2": ((0.16, 0.17, 0.18), 0.0, 0.55, 0.5),
    "tpu": ((0.09, 0.09, 0.095), 0.0, 0.8, 0.5), "rubber": ((0.035, 0.035, 0.037), 0.0, 0.85, 0.4),
    "clear": ((0.85, 0.92, 0.95), 0.0, 0.25, 0.1), "alu": ((0.72, 0.73, 0.74), 1.0, 0.36, 0.3),
    "steel": ((0.62, 0.63, 0.65), 1.0, 0.30, 0.2), "red": ((0.55, 0.03, 0.02), 0.0, 0.4, 0.5), "yellow": ((0.85, 0.62, 0.05), 0.0, 0.5, 0.3),
    "battery": ((0.10, 0.20, 0.45), 0.0, 0.5, 0.5), "pcb": ((0.03, 0.22, 0.12), 0.0, 0.5, 0.1), "pcb2": ((0.05, 0.10, 0.06), 0.0, 0.5, 0.1),
    "gold": ((0.85, 0.65, 0.25), 1.0, 0.25, 0.0), "dark": ((0.03, 0.03, 0.033), 0.0, 0.5, 0.2),
    "face": ((0.012, 0.012, 0.014), 0.0, 0.05, 0.6), "lens": ((0.006, 0.006, 0.01), 0.6, 0.06, 0.2), "screen": ((0.004, 0.004, 0.006), 0.0, 0.1, 0.0),
    "servo": ((0.03, 0.03, 0.035), 0.0, 0.45, 0.4), "backdrop": ((0.80, 0.81, 0.82), 0.0, 0.85, 0.0),
    "ground": ((0.55, 0.55, 0.56), 0.0, 0.9, 0.0),
}
_m = {}
def mat(key):
    if key in _m: return _m[key]
    c, me, ro, bev = COL[key]
    m = bpy.data.materials.new(key); m.use_nodes = True; nt = m.node_tree; b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*c, 1); b.inputs["Metallic"].default_value = me; b.inputs["Roughness"].default_value = ro
    if bev > 0:
        n = nt.nodes.new("ShaderNodeBevel"); n.samples = 6; n.inputs["Radius"].default_value = bev * S; nt.links.new(n.outputs["Normal"], b.inputs["Normal"])
    if key == "clear":
        b.inputs["Emission Color"].default_value = (0.75, 0.9, 1.0, 1); b.inputs["Emission Strength"].default_value = 0.8
    if key == "face":
        b.inputs["Coat Weight"].default_value = 1.0; b.inputs["Coat Roughness"].default_value = 0.03
    _m[key] = m; return m

def reset(w=None, h=None, samples=None):
    bpy.ops.wm.read_factory_settings(use_empty=True); _m.clear(); _mesh.clear(); globals().get("_hwm", {}).clear()
    sc = bpy.context.scene; sc.render.engine = "CYCLES"; sc.cycles.samples = samples or SAMPLES; sc.cycles.use_denoising = True
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences; pr.compute_device_type = "METAL"; pr.get_devices()
        for d in pr.devices: d.use = True
        sc.cycles.device = "GPU"
    except Exception as e: print("GPU off:", e)
    sc.render.resolution_x = w or W; sc.render.resolution_y = h or int(round((w or W) * 2 / 3))
    sc.view_settings.view_transform = "AgX"
    try: sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception as e: print("look:", e)
    wd = bpy.data.worlds.new("w"); sc.world = wd; wd.use_nodes = True
    wd.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1); wd.node_tree.nodes["Background"].inputs[1].default_value = 0.09
    return sc

_mesh = {}
def mesh(part):
    if part not in _mesh:
        bpy.ops.wm.stl_import(filepath=os.path.join(HERE, "build", "asm", part + ".stl"))
        o = bpy.context.selected_objects[0]; me = o.data; bpy.data.objects.remove(o)
        me.materials.append(mat(META["parts"][part]["color"])); _mesh[part] = me
        for p in me.polygons: p.use_smooth = False
    return _mesh[part]

INTERNAL = {"battery", "power_board", "core_board", "pi5", "rail", "pcb_a", "pogo", "stops", "dowels", "mags_a", "pcb_b", "pads_b", "mags_b",
            "head_board", "arm_board", "chassis_board", "gripper_pcb", "latch_springs", "predet_switch", "mag_posts", "socket_cap", "head_frame",
            "pivot_bearings", "dampers", "load_cell"}

def assemble(pose="rest", explode=0.0, skip_inst=(), only_mods=None, internal=False, xform=None, mod_offset=None, override=None, swap=None, skip_mods=()):
    """override: {实例名: 4x4 列表} 替换变换；mod_offset: {模块: (dx,dy,dz) mm} 整体平移（装拆演示）。"""
    objs = []
    for inst, part, m, mod, ex in META["instances"][pose]:
        if inst in skip_inst: continue
        if only_mods and mod not in only_mods: continue
        if mod in skip_mods: continue
        if swap and inst in swap: part = swap[inst]
        if not internal and part in INTERNAL: continue
        if override and inst in override: m = override[inst]
        M = Matrix(m)
        off = Vector(ex) * explode
        if mod_offset and mod in mod_offset: off += Vector(mod_offset[mod])
        M = Matrix.Translation(off) @ M
        o = bpy.data.objects.new(inst, mesh(part)); bpy.context.scene.collection.objects.link(o)
        o.matrix_world = Matrix.Scale(S, 4) @ M if xform is None else xform @ Matrix.Scale(S, 4) @ M
        objs.append(o)
    return objs

def all_pts():
    bpy.context.view_layer.update(); pts = []
    for o in bpy.context.scene.objects:
        if o.type == "MESH" and not o.name.startswith(("backdrop", "prop")): pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    return pts

def studio(direction, lens=70, fill=0.86, key=1.0, floor_z=0.0, focus=None, ortho=False, backdrop=True, shift=(0, 0)):
    sc = bpy.context.scene; pts = all_pts()
    lo = Vector([min(p[k] for p in pts) for k in range(3)]); hi = Vector([max(p[k] for p in pts) for k in range(3)])
    fpts = pts
    if focus:
        a, b = Vector(focus[0]) * S, Vector(focus[1]) * S
        fpts = [Vector((x, y, z)) for x in (a.x, b.x) for y in (a.y, b.y) for z in (a.z, b.z)]
    d = Vector(direction).normalized(); az = math.atan2(d.y, d.x)
    quat = (-d).to_track_quat("-Z", "Y"); R = quat.to_matrix(); right, up = R @ Vector((1, 0, 0)), R @ Vector((0, 1, 0))
    asp = sc.render.resolution_y / sc.render.resolution_x
    us = [p.dot(right) for p in fpts]; vs = [p.dot(up) for p in fpts]
    cu, cv = (min(us) + max(us)) / 2, (min(vs) + max(vs)) / 2
    ctr0 = sum(fpts, Vector()) / len(fpts); ctr = ctr0 + right * (cu - ctr0.dot(right)) + up * (cv - ctr0.dot(up))
    th = 18.0 / lens
    bpy.ops.object.camera_add(); c = bpy.context.object; c.rotation_euler = quat.to_euler(); sc.camera = c
    c.data.clip_start = 0.01; c.data.clip_end = 100
    if ortho:
        c.data.type = "ORTHO"; half_w = max((max(us) - min(us)) / 2, (max(vs) - min(vs)) / 2 / asp) / fill
        c.data.ortho_scale = 2 * half_w; c.location = ctr + d * 5.0
    else:
        c.data.lens = lens; dist = 0.3
        for _ in range(60):
            ok = True
            for p in fpts:
                q = p - (ctr + d * dist); dep = -q.dot(d)
                tw, tv = (th, th * asp) if asp <= 1 else (th / asp, th)          # Blender 自动传感器适配：取长边
                if dep <= 0 or abs(q.dot(right)) > dep * tw * fill or abs(q.dot(up)) > dep * tv * fill: ok = False; break
            if ok: break
            dist *= 1.05
        c.location = ctr + d * dist + (right * shift[0] + up * shift[1]) * dist * th
    zf = floor_z * S
    if backdrop:
        verts, faces, n, Wd = [], [], 24, 10.0
        prof = [(-8.0, 0.0), (2.2, 0.0)] + [(2.2 + 1.5 * math.sin(a), 1.5 - 1.5 * math.cos(a)) for a in [math.pi / 2 * k / n for k in range(1, n + 1)]] + [(3.7, 8.0)]
        for u, h in prof: verts += [(u, -Wd, h), (u, Wd, h)]
        for k in range(len(prof) - 1): faces.append((2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2))
        me = bpy.data.meshes.new("backdrop"); me.from_pydata(verts, [], faces); bd = bpy.data.objects.new("backdrop", me); sc.collection.objects.link(bd)
        for p in me.polygons: p.use_smooth = True
        bd.rotation_euler = (0, 0, az + math.pi); bd.location = (ctr.x, ctr.y, zf); me.materials.append(mat("backdrop"))
    ext = max((hi - lo).length, 0.25) / 0.33
    def area(rel, size, power, sy=None):
        rt = Vector((-math.sin(az), math.cos(az), 0)); fw = Vector((math.cos(az), math.sin(az), 0))
        loc = ctr + (rt * rel[0] + fw * rel[1] + Vector((0, 0, rel[2]))) * ext
        bpy.ops.object.light_add(type="AREA", location=loc); l = bpy.context.object
        l.data.shape = "RECTANGLE"; l.data.size = size * ext; l.data.size_y = (sy or size) * ext; l.data.energy = power * ext * ext
        l.rotation_euler = (ctr - loc).to_track_quat("-Z", "Y").to_euler()
    area((-0.55, 0.45, 0.75), 0.9, 16 * key); area((0.75, 0.35, 0.25), 0.7, 4 * key)
    area((0.15, -0.55, 0.70), 0.25, 12 * key, sy=1.1); area((0.0, 0.05, 1.1), 1.2, 5 * key)
    return c

def render(sc, name, out=None):
    d = os.path.join(HERE, out or OUT); os.makedirs(d, exist_ok=True)
    sc.render.filepath = os.path.join(d, name + ".png"); bpy.ops.render.render(write_still=True); print("WROTE", sc.render.filepath, flush=True)

# ---------- 道具 ----------
def prop_box(key, x0, x1, y0, y1, z0, z1, bevel=1.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0 + x1) / 2 * S, (y0 + y1) / 2 * S, (z0 + z1) / 2 * S))
    o = bpy.context.object; o.name = "prop"; o.scale = ((x1 - x0) * S, (y1 - y0) * S, (z1 - z0) * S); bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(mat(key))
    if bevel: m = o.modifiers.new("b", "BEVEL"); m.width = bevel * S; m.segments = 3
    return o
def arrow(p0, p1, r=3.0, key="accent"):
    """示意箭头（不属于产品）：p0 -> p1，mm。"""
    a, b = Vector(p0) * S, Vector(p1) * S; d = b - a; L_ = d.length; hl = min(L_ * 0.35, 16 * S)
    q = d.normalized().to_track_quat("Z", "Y")
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=r * S, depth=L_ - hl, location=a + d.normalized() * (L_ - hl) / 2)
    o = bpy.context.object; o.name = "prop_arrow"; o.rotation_euler = q.to_euler(); o.data.materials.append(mat(key))
    bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=r * 2.3 * S, radius2=0, depth=hl, location=b - d.normalized() * hl / 2)
    o = bpy.context.object; o.name = "prop_arrow"; o.rotation_euler = q.to_euler(); o.data.materials.append(mat(key))

YB = -20.0; ZL = 40.0
def spot(x, y, z, tgt, power=3.0):
    bpy.ops.object.light_add(type="SPOT", location=(x * S, y * S, z * S)); l = bpy.context.object
    l.data.energy = power; l.data.spot_size = math.radians(35); l.data.shadow_soft_size = 0.01
    l.rotation_euler = (Vector(tgt) * S - l.location).to_track_quat("-Z", "Y").to_euler()
SH = (104.0, YB, 385.0 + ZL)          # 右肩口中心（世界）
ARM = ("arm_r", "grip_r")
# ---------- 场景 ----------
def sc_front34(sc):
    assemble("rest"); studio((0.62, 0.78, 0.22), fill=0.84); render(sc, "01_assembled_front34")
def sc_rear34(sc):
    assemble("rest"); studio((-0.60, -0.80, 0.26), fill=0.84); render(sc, "02_assembled_rear34")
def sc_side(sc):
    assemble("rest"); studio((1.0, 0.0, 0.05), fill=0.84, lens=85); render(sc, "03_assembled_side")
def sc_exploded(sc):
    E = 90.0
    assemble("rest", explode=E, xform=Matrix.Translation((0, 0, 1.4 * E * S)))      # 底盘留在地面，其余向上展开
    studio((0.62, 0.78, 0.22), fill=0.9); render(sc, "04_exploded")
def _attach(sc, name, dx, swap=None, arrows=()):
    assemble("rest", mod_offset={"arm_r": (dx, 0, 0), "grip_r": (dx, 0, 0)}, swap=swap)
    for a in arrows: arrow(*a)
    studio((0.55, 0.80, 0.28), fill=0.9, focus=((40, -110, 280), (320, 280, 500)))
    render(sc, name)
def sc_attach1(sc):   # 对准：插头离开插座 70 mm，主键朝前
    _attach(sc, "05_attach_1_align", 70.0, arrows=[((SH[0] + 150, YB + 70, SH[2] + 62), (SH[0] + 95, YB + 70, SH[2] + 62))])
def sc_attach2(sc):   # 推入：锁板自动卡住（咔嗒）
    _attach(sc, "06_attach_2_push_lock", 0.0, arrows=[((SH[0] + 120, YB + 70, SH[2] + 62), (SH[0] + 80, YB + 70, SH[2] + 62))])
def sc_attach3(sc):   # 按住释放钮，锁板让开，拔出
    _attach(sc, "07_attach_3_press_release", 18.0, swap={"latch_plate_sr": "latch_plate_p", "btn_sr": "btn_shoulder_p"},
            arrows=[((SH[0] - 2, YB + 110, SH[2]), (SH[0] - 2, YB + 66, SH[2])), ((SH[0] + 95, YB + 70, SH[2] + 62), (SH[0] + 150, YB + 70, SH[2] + 62))])
def sc_iface_socket(sc):   # 接口特写：躯干侧插座（A 面，弹簧顶针）
    assemble("rest", skip_mods=ARM, internal=True)
    spot(SH[0] + 160, YB + 40, SH[2] + 30, SH)
    studio((0.85, 0.42, 0.30), fill=0.92, lens=100, focus=((95, YB - 50, SH[2] - 50), (110, YB + 70, SH[2] + 50)))
    render(sc, "08_interface_socket_A")
def sc_iface_plug(sc):     # 接口特写：模块侧插头（B 面，焊盘）
    assemble("rest", only_mods=ARM, internal=True)
    spot(SH[0] - 160, YB + 40, SH[2] + 30, SH)
    studio((-0.85, 0.40, 0.25), fill=0.92, lens=100, focus=((95, YB - 40, SH[2] - 40), (125, YB + 40, SH[2] + 40)), floor_z=0)
    render(sc, "09_interface_plug_B")
def sc_climb(sc):          # 越障：右前轮压上 25 mm 门槛，后摆桥摆动保持四轮着地
    assemble("climb")
    prop_box("ground", 115, 215, 70, 330, 0, 25.0, bevel=1.5)
    studio((0.70, 0.62, 0.20), fill=0.9, lens=85, focus=((-200, -200, 0), (220, 330, 260)))
    render(sc, "10_chassis_threshold_25mm")
def sc_chassis(sc):        # 底盘结构（去掉躯干以上）
    assemble("climb", only_mods=("chassis",))
    prop_box("ground", 115, 215, 70, 330, 0, 25.0, bevel=1.5)
    studio((0.55, 0.70, 0.45), fill=0.9, lens=85); render(sc, "11_chassis_rocker")

# ================= 模块爆炸图（含每颗螺钉、热熔螺母、铜柱） =================
sys.path.insert(0, HERE)
import numpy as np
import fasteners_h1 as FH
PORT_PARTS = ("socket_", "socket_cap_", "mag_posts_", "latch_plate_", "latch_springs_", "predet_", "btn_", "pcb_a_", "pogo_", "stops_", "dowels_", "mags_a_")
def port_insts(tag): return [p + tag for p in PORT_PARTS]
def plug_insts(tag): return ["plug_" + tag, "pcb_b_" + tag, "pads_b_" + tag, "mags_b_" + tag]
COL["screw"] = ((0.70, 0.71, 0.73), 1.0, 0.28, 0.1); COL["brass"] = ((0.80, 0.58, 0.25), 1.0, 0.30, 0.1)
def lathe(name, prof, n=24, closed=True):
    verts, faces = [], []
    for r, z in prof:
        for k in range(n):
            a = 2 * math.pi * k / n + (math.pi / n if n == 6 else 0)
            verts.append((r * math.cos(a) * S, r * math.sin(a) * S, z * S))
    m = len(prof)
    for i in range(m if closed else m - 1):
        j = (i + 1) % m
        for k in range(n):
            k2 = (k + 1) % n
            faces.append((i * n + k, i * n + k2, j * n + k2, j * n + k))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.validate(); return me
_hwm = {}
def hw_mesh(kind, d, L, D_=None):
    key = (kind, d, L, D_)
    if key in _hwm: return _hwm[key]
    if kind in ("shcs", "bhcs", "pan"):
        dk, k = {"shcs": (1.5 * d + 0.9, d), "bhcs": (1.9 * d, 0.55 * d), "pan": (2.0 * d, 0.7 * d)}[kind]
        prof = [(0.001, -k), (dk / 2 - 0.3, -k), (dk / 2, -k + 0.3), (dk / 2, 0), (d / 2, 0), (d / 2, L - 0.3), (d / 2 - 0.3, L), (0.001, L)]
        me = lathe("hw", prof, 24, closed=False); me.materials.append(mat("screw"))
    elif kind == "csk":
        prof = [(0.001, 0), (d, 0), (d / 2, 0.6 * d), (d / 2, L - 0.3), (d / 2 - 0.3, L), (0.001, L)]
        me = lathe("hw", prof, 24, closed=False); me.materials.append(mat("screw"))
    elif kind == "bearing":
        me = lathe("hw", [(d / 2, 0), (D_ / 2, 0), (D_ / 2, L), (d / 2, L)], 48); me.materials.append(mat("screw"))
    elif kind == "insert":
        me = lathe("hw", [(d / 2, 0), (2.1, 0), (2.1, L), (d / 2, L)], 24); me.materials.append(mat("brass"))
    elif kind == "nut":
        rc = {3: 3.18, 5: 4.62}[d]; me = lathe("hw", [(d / 2, 0), (rc, 0), (rc, L), (d / 2, L)], 6); me.materials.append(mat("screw"))
    else:   # standoff
        rc = {2.5: 2.89, 3: 3.18}[d]; me = lathe("hw", [(d / 2 - 0.2, 0), (rc, 0), (rc, L), (d / 2 - 0.2, L)], 6); me.materials.append(mat("brass"))
    _hwm[key] = me; return me
HOST = {"plug_neck": "neck_base", "plug_sr": "shoulder_case_r", "plug_sl": "shoulder_case_l", "plug_wr": "gripper_body_r", "plug_wl": "gripper_body_l",
        "socket_wr": "wrist_flange_r", "socket_wl": "wrist_flange_l", "plug_waist": "waist_riser", "carry_handle": "bridge"}
def add_hw(pose, insts, offs, pull=28.0):
    for gid, a, kind, d, L, W, mod, D_ in FH.world_hw(pose):
        if a not in insts: continue
        W = np.array(W); ax = W[:3, 2]
        if kind in ("insert", "bearing"):
            off = np.array(offs.get(HOST.get(a, a) if gid not in ("F08i", "F09i", "F17i", "F18i", "F20i", "F03i") else a, offs.get(a, (0, 0, 0))), float)
        elif kind == "nut":
            off = np.array(offs.get(HOST.get(a, a), offs.get(a, (0, 0, 0))), float) + ax * pull * 0.5
        elif kind == "standoff":
            off = np.array(offs.get(a, (0, 0, 0)), float) + ax * pull * 0.6
        else:
            off = np.array(offs.get(a, (0, 0, 0)), float) - ax * pull
        W[:3, 3] += off
        o = bpy.data.objects.new("hw_" + gid, hw_mesh(kind, d, L, D_)); bpy.context.scene.collection.objects.link(o)
        o.matrix_world = Matrix.Scale(S, 4) @ Matrix(W.tolist())
def assemble_x(pose, insts, offs, skip_parts=("torso_hw",)):
    for inst, part, m, mod, ex in META["instances"][pose]:
        if inst not in insts or part in skip_parts: continue
        M = Matrix(m); off = Vector(offs.get(inst, (0, 0, 0)))
        o = bpy.data.objects.new(inst, mesh(part)); bpy.context.scene.collection.objects.link(o)
        o.matrix_world = Matrix.Scale(S, 4) @ (Matrix.Translation(off) @ M)
def inst_R(pose, name):
    for inst, part, m, mod, ex in META["instances"][pose]:
        if inst == name:
            A = np.array(m)[:3, :3]; U, _, Vt = np.linalg.svd(A); return U @ Vt
def mods_insts(pose, mods): return [i for i, p, m, mod, ex in META["instances"][pose] if mod in mods]
def explode_scene(sc, name, pose, insts, offs, direction, lens=70, fill=0.88, pull=28.0, hw=True):
    assemble_x(pose, insts, offs)
    if hw: add_hw(pose, set(insts), offs, pull)
    bpy.context.view_layer.update()
    zmin = min(p.z for p in all_pts()) / S
    studio(direction, lens=lens, fill=fill, floor_z=zmin - 2); render(sc, name)

def sc_x_head(sc):
    O = {}
    for i in plug_insts("neck"): O[i] = (0, 0, -70)
    O.update({"pcb_b_neck": (0, 0, -100), "pads_b_neck": (0, 0, -100), "mags_b_neck": (0, 0, -100), "neck_base": (0, 0, 0),
              "S7": (0, 0, 55), "S7_horn": (0, 0, 80), "neck_yoke": (0, 0, 110), "S8": (75, 0, 110), "S8_horn": (100, 0, 110),
              "head_frame": (0, 0, 190), "head_camera": (0, 45, 215), "head_lens": (0, 55, 215), "head_display": (0, 28, 200), "head_screen": (0, 28, 200),
              "speaker": (55, 0, 190), "head_board": (0, -45, 190), "head_front": (0, 140, 190), "head_back": (0, -140, 190), "face_plate": (0, 200, 190)})
    explode_scene(sc, "12_explode_head", "zero", mods_insts("zero", ("head",)), O, (0.62, 0.74, 0.26), fill=0.9)
def _arm_offs(side="r"):
    sx = 1 if side == "r" else -1
    X = lambda x, y, z: (sx * x, y, z)
    O = {}
    for i in plug_insts("s" + side): O[i] = X(-60, 0, 0)
    for i in ("pcb_b_s", "pads_b_s", "mags_b_s"): O[i + side] = X(-90, 0, 0)
    c = {"shoulder_case": X(0, 0, 0), "arm_board": X(0, 75, 0), "S1": X(40, 0, 0), "S1_horn": X(62, 0, 0), "shoulder_yoke": X(95, 0, 0),
         "S2": X(95, -70, 0), "S2_horn": X(95, 45, 0), "upper_arm": X(95, 0, -80), "S3": X(160, 0, -80), "S3_horn": X(185, 0, -80),
         "forearm": X(95, 0, -165), "grip_sleeve": X(95, -85, -165), "teach_button": X(130, 0, -165), "S4": X(160, 0, -165), "S4_horn": X(185, 0, -165),
         "wrist": X(95, 0, -250), "S5": X(95, -80, -250), "S5_horn": X(95, 0, -290), "wrist_flange": X(95, 0, -330), "wrist_camera": X(95, 45, -330), "wrist_lens": X(95, 50, -330)}
    for k, v in c.items(): O[f"{k}_{side}"] = v
    for i in port_insts("w" + side): O[i] = X(95, 0, -395)
    return O
def sc_x_arm(sc):
    sc.render.resolution_x, sc.render.resolution_y = 1800, 2400
    explode_scene(sc, "13_explode_arm_r", "zero", mods_insts("zero", ("arm_r",)), _arm_offs("r"), (0.70, 0.62, 0.22), fill=0.8)
def sc_x_grip(sc):
    R = inst_R("zero", "plug_wr")
    loc_ = {}
    for i in plug_insts("wr"): loc_[i] = (0, 0, -55)
    for i in ("pcb_b_wr", "pads_b_wr", "mags_b_wr"): loc_[i] = (0, 0, -80)
    loc_.update({"gripper_body_r": (0, 0, 0), "gripper_cover_r": (0, -150, 0), "gripper_pcb_r": (0, -115, 0), "S6_r": (0, -80, -10), "S6_horn_r": (0, -60, -10),
                 "pinion_g_r": (0, -40, -10), "rods_r": (0, 0, 40), "carriage_a_r": (28, 0, 65), "carriage_b_r": (-28, 0, 65),
                 "finger_a_r": (28, 0, 100), "load_cell_r": (28, 0, 125), "finger_sheath_a_r": (28, 0, 150), "fingertip_a_r": (28, 0, 175), "pad_a_r": (48, 0, 175),
                 "finger_b_r": (-28, 0, 100), "pad_b_r": (-48, 0, 100)})
    O = {k: tuple(R @ np.array(v, float)) for k, v in loc_.items()}
    sc.render.resolution_x, sc.render.resolution_y = 2000, 2400
    explode_scene(sc, "14_explode_gripper_r", "zero", mods_insts("zero", ("grip_r",)), O, (0.55, -0.78, 0.30), fill=0.8, pull=22)
def sc_x_chassis(sc):
    O = {}
    for i in plug_insts("waist"): O[i] = (0, 0, 75)
    for i in ("pcb_b_waist", "pads_b_waist", "mags_b_waist"): O[i] = (0, 0, 100)
    O.update({"waist_riser": (0, 0, 40), "base_body": (0, 0, 0), "chassis_board": (0, 0, -45), "base_bottom": (0, 0, -80), "front_beam": (0, 70, 0), "lidar_cover": (0, 70, 35),
              "rear_beam": (0, -70, 0), "pivot_shaft": (0, -125, 0), "pivot_bearings": (0, -30, 0), "dampers": (0, -70, 30)})
    for k, sy in (("fr", 1), ("fl", 1), ("rr", -1), ("rl", -1)):
        sx = 1 if k[1] == "r" else -1
        O[f"pod_{k}"] = (sx * 70, sy * 70, 0); O[f"WS_{k}"] = (sx * 35, sy * 70, 0); O[f"WS_horn_{k}"] = (sx * 100, sy * 70, 0)
        O[f"hub_{k}"] = (sx * 125, sy * 70, 0); O[f"tire_{k}"] = (sx * 165, sy * 70, 0)
    sc.render.resolution_x, sc.render.resolution_y = 2400, 1800
    explode_scene(sc, "15_explode_chassis", "rest", mods_insts("rest", ("chassis",)), O, (0.60, 0.68, 0.42), fill=0.9)
def sc_x_torso(sc):
    O = {"chest_front": (0, 210, 60), "chest_back": (0, -210, 60), "belly_front": (0, 210, -50), "belly_back": (0, -210, -50), "light_strip": (0, 250, 60),
         "bridge": (0, 0, 110), "carry_handle": (0, -240, 140), "rail_r": (0, 0, 0), "rail_l": (0, 0, 0), "board_frame": (0, 0, 0), "pi5": (0, 70, 0), "core_board": (0, -75, 0),
         "waist_base": (0, 0, -100), "power_board": (0, 0, -55), "battery": (0, -60, -60), "battery_door": (0, -270, -50),
         "estop": (0, -270, 60), "estop_ring": (0, -255, 60), "power_button": (0, -270, 60), "charge_port": (0, -255, -50)}
    for i in port_insts("neck"): O[i] = (0, 0, 160)
    for i in port_insts("sr"): O[i] = (55, 0, 110)
    for i in port_insts("sl"): O[i] = (-55, 0, 110)
    for i in port_insts("waist"): O[i] = (0, 0, -150)
    sc.render.resolution_x, sc.render.resolution_y = 2400, 2000
    explode_scene(sc, "16_explode_torso", "rest", mods_insts("rest", ("torso",)), O, (0.93, 0.22, 0.30), fill=0.82)
def sc_x_port(sc):
    R = inst_R("rest", "socket_sr")
    loc_ = {"socket_cap_sr": (0, 0, -75), "mag_posts_sr": (0, 0, -60), "pcb_a_sr": (0, 0, -40), "pogo_sr": (0, 0, -40), "stops_sr": (0, 0, -40), "dowels_sr": (0, 0, -40), "mags_a_sr": (0, 0, -30),
            "socket_sr": (0, 0, 0), "latch_plate_sr": (70, 0, 0), "latch_springs_sr": (-55, 0, 0), "predet_sr": (-60, -30, -20), "btn_sr": (110, 0, 0),
            "plug_sr": (0, 0, 70), "pcb_b_sr": (0, 0, 100), "pads_b_sr": (0, 0, 100), "mags_b_sr": (0, 0, 115)}
    O = {k: tuple(R @ np.array(v, float)) for k, v in loc_.items()}
    sc.render.resolution_x, sc.render.resolution_y = 2400, 1600
    explode_scene(sc, "17_explode_interface", "rest", list(loc_), O, (0.35, 0.85, 0.40), lens=85, fill=0.9, pull=24)

for s_ in scenes:
    sc = reset(); globals()["sc_" + s_](sc)
