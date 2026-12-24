# RWC 嗅觉和味觉模块

**没有打样，没有实测，不能照此生产。** 图册里标明了每个零件离量产还差什么。

先看 **`product_zh.pdf`**（产品版 0.1，11 页）：探头、气味滤头、尝味胶囊、电路、统一信号、三个阶段、故障、新材料、离量产的差距。

| 部分 | 文件 |
|---|---|
| P1 探头：管内七个环，测咸淡和温度 | `cad/probe.py`、`cad/p1_probe.step`；电场 `calc/cell.py`；要等多久、怎么换水 `calc/settle.py` |
| P1 读数电路（KiCad 原理图） | [`probe-board/`](probe-board/设计说明.md) |
| RWC-TM-01 可 3D 打印外壳（8 触点磁吸接口 v2 草案） | [`CAD_README.md`](CAD_README.md)、`cad/taste_enclosure.py`、`stl/taste_base.stl`、`stl/taste_lid.stl`、`verify_taste_cad.py` |
| C1 尝味胶囊：一次性，咸甜酸鲜辣 | [`docs/capsule_zh.md`](docs/capsule_zh.md)；各种观测办法的信号大小 `calc/observe.py` |
| G1 气味滤头：可换 | [`docs/smell-head_zh.md`](docs/smell-head_zh.md)；`calc/gas.py` |
| 统一信号：给人、程序、agent | [`signal/`](signal/README.md) |
| 实验室、工业、日常三个阶段，可靠性和量产 | [`docs/stages_zh.md`](docs/stages_zh.md)、`docs/fmea.csv`、`calc/reliability.py` |

早期概念草图，留作记录：`sketch_zh.pdf`（TS1 探头）、`station_zh.pdf`（台面版）。**TS1 的外露环探头已经作废**：放进小碗读数会偏多达 80 %，改成了 P1 的管内电极。

- 原理和仿真见 [`docs/research/robot-smell-and-taste`](../../docs/research/robot-smell-and-taste/README.zh.md)，接口照 [RWC 模块标准 v2.0 草案](../../docs/specs/rwc-module-standard-v2-draft.zh.md)。
- 装到 H1A 手腕上要另做转接座；先做实验 1。
- 开源，不申请专利。没有系统查过别人的专利，动手做之前要查一次。

生成图册：`python3 draw_product.py`（草图是 `draw.py`、`draw_station.py`），再把得到的 HTML 用浏览器打印成 A4 横向 PDF，边距选“无”。`cad/` 要 cadquery，`calc/cell.py` 要 numpy 和 scipy，其余只要 numpy 或标准库。

## 产品版里外来数据的出处

各文档里都附了链接，这里只列图册正文直接用到的。

- 电极放在管里、两头电极相连、电场关在管内：[Sea-Bird SBE 4 手册](https://ftp.soest.hawaii.edu/pibhmc/Calibration_Manuals/SBE04_brochure.pdf)
- PEEK 加 316L 的工业电导传感器有食品接触声明：Endress+Hauser CLS54、CLD134（厂家下载站，GB 4806 声明）
- 测温芯片：[TI TMP1826](https://www.ti.com/lit/ds/symlink/tmp1826.pdf)，数字来自网页摘录
- 误吞检查筒：[16 CFR 1501.4](https://www.law.cornell.edu/cfr/text/16/1501.4)

## 草图里外来数据的出处

多数只看了摘要，动手前要读原文。

- 辣椒素碳电极，丝网印刷电极线性范围 0.5–35 µmol/L：[Kachoosangi 等，2008](https://pubs.rsc.org/en/content/articlelanding/2008/an/b803588a)
- 类脂膜测苦和涩：[Kobayashi 等，2010](https://pmc.ncbi.nlm.nih.gov/articles/PMC3274227/)
- 蔗糖酶电极 0.5–4.5 mmol/L：检索结果里的摘要，原文待核对
- 核苷酸酶电极：[肌苷酸双酶传感器，2020](https://agris.fao.org/search/en/records/65dfdc810f3e94b9e5dcf623)
- 鲜味协同公式的系数 1218：[PMC8701721 表 5](https://pmc.ncbi.nlm.nih.gov/articles/PMC8701721/table/foods-10-02968-t005)
- 辣和约 43 °C 的热打开同一个受体：[TRPV1 综述](https://www.ncbi.nlm.nih.gov/books/NBK5244/)
- 花椒的麻约 50 Hz：[Hagura 等，2013](https://pmc.ncbi.nlm.nih.gov/articles/PMC3779329)；持续按压使麻感减弱：[Cataldo 等，2021](https://discovery-pp.ucl.ac.uk/10120504/1/rspb.2020.2914.pdf)
- 涩与唾液润滑，机理仍有争议：[综述](https://pmc.ncbi.nlm.nih.gov/articles/PMC7465539)
- 每种食物约 3–40 种关键气味分子：[Dunkel 等，2014](https://pubmed.ncbi.nlm.nih.gov/24939725/)

没有出处、属于我们的假设或设想：辣椒素在油和水之间的分配（按 1000 倍算）、用两池电导比核对稀释倍数、用紫外光测麻、加蛋白看浑浊测涩、热汤更辣。
斯科维尔值按每 mg/kg 辣椒素约 16 换算，是通行的约数。
