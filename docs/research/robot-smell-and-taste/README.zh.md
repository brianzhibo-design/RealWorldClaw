# 把气味存成分子，而不是数据：机器人的嗅觉与味觉

[English](README.md) · 论文：[中文 PDF](paper_zh.pdf)、[English PDF](paper_en.pdf) · [一页简报](brief_zh.pdf)

**状态：只有设计、公开数据检验和仿真，没有做过任何实物实验。** 预印本草稿 v0.1，2026 年 12 月 22 日，未经同行评审。

机器人要长期闻气味、尝味道，难点不在传感器不够灵敏，而在它们会漂移、会中毒，读数又彼此雷同。这套方案不去找更灵敏的传感器，而是让机器人随时和合格样品当场比较。便宜的检测对不上，才动用耗材。

| 级别 | 测什么 | 什么时候用 |
|---|---|---|
| 0 自己的记录 | 称重、温度、相机、力、声音 | 每道菜 |
| 1 可重复用的探头 | 机器人加入称量过的盐，前后各测一次电导 | 每道菜 |
| 2 一次性化学 | 钠、钾、pH、酸、谷氨酸试片；加一滴酸或碱 | 配方不明或可疑的菜 |
| 3 气味比较 | 捕集膜、升温、当场闻合格那份作参照 | 每天几批 |

## 主要结果

| 结论 | 数字 | 依据 |
|---|---|---|
| 16 个金属氧化物传感器只相当于约 2 个独立量 | 1.4–2.6 | 公开数据 |
| 当场闻 3 次同种气体，漂移大部分被消掉 | 浓度读数的偏差从 1.35–3.86 倍降到 1.10–1.29 倍 | 公开数据 |
| 放了一个月以上的参照，和没有参照一样 | 同一批样本，偏差 1.68 倍对 1.72 倍 | 公开数据 |
| 没标定过的同型传感器，和标定过的一样准 | 偏差都是 1.19 倍 | 公开数据 |
| 1 个传感器加捕集膜，胜过 16 个传感器直接测 | 约 4 个独立量对约 2 个 | 仿真 |
| 机器人加称量过的盐，就等于给电导探头做标定 | 不管探头漂移多少，九成盐误差在 0.18 个百分点内 | 仿真 |
| 六种味觉读数合起来，比任何一种单独更能发现做菜失误 | 73% 对最多 51% | 仿真 |

它做不到的事：闻一下就说出任意气味是什么，或者判断食品是否安全。

已知的弱点：捕集膜在空气里反复加热的寿命、油污、耗材成本。成本、良率和量产数字都是估算，多数零件没有询价。

## 文件

| 路径 | 内容 |
|---|---|
| `paper_zh.pdf`、`paper_en.pdf`、`tex/` | 论文和 LaTeX 源文件 |
| `brief_zh.pdf`、`brief/` | 一页简报和源文件 |
| `code/` | 数据分析和仿真脚本，假设值集中写在每个脚本开头 |
| `results/` | 论文里的数字，每个脚本一个 JSON 文件 |
| `figures/` | 由 `results/` 画出的图 |

## 复现

两份公开数据不在这里转发。先下载一次，再运行一个脚本（普通电脑约两分钟）：

```bash
mkdir -p data
curl -L -o data/uci270.zip "https://archive.ics.uci.edu/static/public/270/gas+sensor+array+drift+dataset+at+different+concentrations.zip"
curl -L -o data/uci362.zip "https://archive.ics.uci.edu/static/public/362/gas+sensors+for+home+activity+monitoring.zip"
python3 -m venv venv
venv/bin/pip install -r code/requirements.txt
PYTHON=venv/bin/python sh reproduce.sh
```

发布的数字用 Python 3.13 算出。画图需要 Noto Sans CJK SC 字体。

重新排版论文：在 `tex/` 里运行 `latexmk -xelatex paper_zh.tex` 和 `latexmk -pdf paper_en.tex`，中文版需要 `ctex` 和 Noto CJK 字体。重新生成简报：在 `brief/` 里依次运行 `npm install`、`npx playwright install chromium`、`node build.mjs`。

数据来源：[UCI 270](https://doi.org/10.24432/C5MK6M)（气体传感器阵列漂移，说明页注明仅供研究使用）和 [UCI 362](https://doi.org/10.24432/C5BS4F)（家庭活动监测）。使用时请像论文里那样引用原作者。

## 来证明它是错的

论文表 7 列了 11 个实验，每个都写明出现什么结果就说明方案错了，以及那时该怎么改。前六个最便宜。欢迎提交结果，失败的结果最有用。

## 许可证

文字和图：[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。`code/` 里的全部内容、`brief/build.mjs` 和 `reproduce.sh`：Apache-2.0，与仓库其他部分相同。作者不为本方案申请专利，任何人都可以制造、修改和销售。

推导、代码、作图和文稿初稿由 AI 助手按作者的要求完成，声明见论文。
