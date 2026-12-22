# RWC-TS1 味觉模块（概念草图 0.1）

`sketch_zh.pdf` 共 3 页：外形、接口、电路框图。**没有打样，没有实测，不能照此生产。**

- 主力是可重复用的四电极电导探头，加盐前后各测一次；一次性试片是可选项。原理和仿真见 [`docs/research/robot-smell-and-taste`](../../docs/research/robot-smell-and-taste/README.zh.md)。
- 接口照 [RWC 模块标准 v2.0 草案](../../docs/specs/rwc-module-standard-v2-draft.zh.md) 的 8 触点磁吸接口。装到 H1A 手腕上要另做转接座。
- 电极材料、环宽、杆长、耗电和芯片型号都未定；先做实验 1。

`python3 draw.py` 生成 `sketch_zh.html`，再用浏览器打印成 A4 横向 PDF，边距选“无”。
