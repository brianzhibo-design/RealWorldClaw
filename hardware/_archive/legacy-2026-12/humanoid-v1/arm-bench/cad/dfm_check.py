"""RWC-B1 可制造性自查（自动部分）：对 stl/ 下每个打印件（已按打印朝向摆放）
  1. 局部壁厚：表面随机取点，沿内法线打射线到对面表面的距离；统计薄于 1.2 / 1.6 / 2.0 mm 的面积比例和 1% 分位壁厚；
  2. 悬垂：法线朝下、与竖直夹角 > 45°、且不贴平台的面积（需要支撑或桥接）；
  3. 贴床面积；
  4. 能否放进 250 × 250 × 250 平台。
结果 -> build/dfm_auto.csv。按三维模型计算，未切片、未试打。
"""
import csv, json, os, sys
import numpy as np
import trimesh
HERE = os.path.dirname(os.path.abspath(__file__))
STL = os.path.join(HERE, "..", "stl")
rng = np.random.default_rng(1)

def ray_first_hit(O, Dv, V0, E1, E2, chunk=24):
    out = np.full(len(O), np.inf)
    for i in range(0, len(O), chunk):
        o = O[i:i + chunk, None, :]; d = Dv[i:i + chunk, None, :]
        p = np.cross(d, E2[None]); det = np.einsum("ijk,ijk->ij", np.broadcast_to(E1[None], p.shape), p)
        ok = np.abs(det) > 1e-12; inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
        s = o - V0[None]; u = np.einsum("ijk,ijk->ij", s, p) * inv
        q = np.cross(s, np.broadcast_to(E1[None], s.shape)); v = np.einsum("ijk,ijk->ij", np.broadcast_to(d, q.shape), q) * inv
        t = np.einsum("ijk,ijk->ij", np.broadcast_to(E2[None], q.shape), q) * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-4)
        t = np.where(hit, t, np.inf); out[i:i + chunk] = t.min(axis=1)
    return out

def check(path, n=700):
    m = trimesh.load_mesh(path)
    tri = m.triangles; V0 = tri[:, 0]; E1 = tri[:, 1] - V0; E2 = tri[:, 2] - V0
    pts, fi = trimesh.sample.sample_surface(m, n, seed=1)
    nrm = m.face_normals[fi]
    th = ray_first_hit(pts - nrm * 1e-3, -nrm, V0, E1, E2)
    th = th[np.isfinite(th)]
    A = m.area_faces; Nz = m.face_normals[:, 2]; zc = m.triangles_center[:, 2]
    over = A[(Nz < -0.7071) & (zc > 0.3)].sum()
    bed = A[(Nz < -0.99) & (zc < 0.3)].sum()
    ext = m.extents
    return dict(t1=float(np.percentile(th, 1)), f12=float((th < 1.2).mean()), f16=float((th < 1.6).mean()), f20=float((th < 2.0).mean()),
                over_cm2=over / 100, bed_cm2=bed / 100, ext="×".join(f"{e:.0f}" for e in ext), fit=bool(all(e <= 250 for e in ext)), tris=len(m.faces))

if __name__ == "__main__":
    rows = []
    files = sorted(f for f in os.listdir(STL) if f.endswith(".stl"))
    for f in files:
        r = check(os.path.join(STL, f)); r["part"] = f[:-4]; rows.append(r)
        print(f"{r['part']:20s} 1%壁厚 {r['t1']:.2f}  <1.2: {r['f12']*100:4.1f}%  <1.6: {r['f16']*100:4.1f}%  <2.0: {r['f20']*100:4.1f}%  悬垂 {r['over_cm2']:.1f} cm2  贴床 {r['bed_cm2']:.1f} cm2  {r['ext']}", flush=True)
    with open(os.path.join(HERE, "build", "dfm_auto.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh); w.writerow(["零件", "1% 分位壁厚 mm", "<1.2 mm 面积比", "<1.6 mm 面积比", "<2.0 mm 面积比", "悬垂面积 cm2", "贴床面积 cm2", "打印包络", "放进 250 平台"])
        for r in rows: w.writerow([r["part"], round(r["t1"], 2), f"{r['f12']*100:.1f}%", f"{r['f16']*100:.1f}%", f"{r['f20']*100:.1f}%", round(r["over_cm2"], 1), round(r["bed_cm2"], 1), r["ext"], "是" if r["fit"] else "否"])
