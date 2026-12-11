"""导出整机装配 STEP（待机姿态，含外购件示意体，按模块分组）。python export_asm_step.py"""
import os
from build123d import Compound, export_step
import draw_h1 as H
HERE = os.path.dirname(os.path.abspath(__file__))
mods = {}
for inst, part, mod, s in H.world_shapes("rest", skip=set()):
    s.label = inst; mods.setdefault(mod, []).append(s)
top = Compound(children=[Compound(children=v, label=k) for k, v in mods.items()], label="RWC-H1_rest")
out = os.path.join(HERE, "step", "RWC-H1-00-000_总装_待机姿态.step"); export_step(top, out); print("WROTE", out, sum(len(v) for v in mods.values()))
