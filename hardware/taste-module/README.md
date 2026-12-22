# RWC 嗅觉和味觉模块（概念草图 0.1）

**没有打样，没有实测，不能照此生产。**

| 文件 | 内容 |
|---|---|
| `sketch_zh.pdf`（3 页） | TS1 咸淡探头：外形、接口、电路。每道菜都用 |
| `station_zh.pdf`（7 页） | 台面版完整方案：四种信号怎么拆开、怎么量化；嗅觉模块 OS1；味觉模块 TS2（咸酸甜苦鲜，加辣和涩） |

- 原理和仿真见 [`docs/research/robot-smell-and-taste`](../../docs/research/robot-smell-and-taste/README.zh.md)，接口照 [RWC 模块标准 v2.0 草案](../../docs/specs/rwc-module-standard-v2-draft.zh.md)。
- 装到 H1A 手腕上要另做转接座。材料、尺寸、耗电和芯片型号都未定；先做实验 1。

生成：`python3 draw.py`、`python3 draw_station.py`，再把得到的 HTML 用浏览器打印成 A4 横向 PDF，边距选“无”。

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
