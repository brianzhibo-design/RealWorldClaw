// Builds ../brief_zh.pdf, the one-page brief in Chinese. Usage: npm install && npx playwright install chromium && node build.mjs
import katex from "katex";
import fs from "fs";
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const $ = (s, d = false) => katex.renderToString(s, { displayMode: d, throwOnError: true, output: "html" });
const tag = (t) => `<span class="tag ${{ 数据: "d", 仿真: "s", 推断: "i" }[t]}">${t}</span>`;
const J = JSON.parse(fs.readFileSync("../results/trap_release.json")).curve,
  C = { T: J.T, a: J.fresh, b: J.aged, ta: J.tops.fresh, tb: J.tops.aged };
// ---------- release-curve chart (units: 0.1 mm)
const W = 740,
  H = 400,
  x0 = 16,
  x1 = 724,
  y0 = 292,
  y1 = 92,
  lo = 70,
  hi = 282,
  X = (t) => x0 + ((t - lo) / (hi - lo)) * (x1 - x0),
  Y = (v) => y0 - v * (y0 - y1);
const path = (k) =>
  C.T.map((t, i) => [t, C[k][i]])
    .filter(([t]) => t >= lo && t <= hi)
    .map(([t, v], i) => (i ? "L" : "M") + X(t).toFixed(1) + " " + Y(v).toFixed(1))
    .join("");
const names = ["丁二酮（奶油香）", "2-乙酰吡咯啉（米饭香）", "香兰素"];
const at = (k, t) => {
  let j = C.T.reduce((b, v, i) => (Math.abs(v - t) < Math.abs(C.T[b] - t) ? i : b), 0);
  return C[k][j];
};
const chart = `<svg viewBox="0 0 ${W} ${H}" class="chart"><text x="${x0}" y="28" class="h">老化后峰高减半，位置只移约 4 °C（仿真）</text>
<path d="M${x0} ${y0}H${x1}" class="ax"/><path d="${path("b")}" class="lb"/><path d="${path("a")}" class="la"/>
${names.map((n, i) => `<text x="${X(C.ta[i]) + (i == 0 ? 0 : i == 1 ? -6 : 0)}" y="${Y(at("a", C.ta[i])) - 15}" class="n m">${n}</text>`).join("")}
<path d="M584 20h32" class="la"/><text x="626" y="29" class="n">新传感器</text><path d="M584 54h32" class="lb"/><text x="626" y="63" class="n">老化后</text>
${[100, 150, 200, 250].map((t) => `<path d="M${X(t)} ${y0}v7" class="ax"/><text x="${X(t)}" y="${y0 + 34}" class="n m">${t}</text>`).join("")}<text x="${(x0 + x1) / 2}" y="${y0 + 64}" class="n m">释放温度（°C）</text><text x="${(x0 + x1) / 2}" y="${y0 + 98}" class="n m">老化：灵敏度减半、响应慢一倍、吸附剂少两成</text></svg>`;
// ---------- schematic
const g = (x, y, t, c = "") => `<text x="${x}" y="${y}" class="n m ${c}">${t}</text>`;
const scheme = `<svg viewBox="0 0 1080 400" class="scheme">
<defs><marker id="a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="#191919"/></marker></defs>
<text x="4" y="26" class="h">3 级：同一个传感器，几分钟内先闻参照，再闻样品</text>
<rect x="46" y="126" width="196" height="190" rx="22" class="b"/><rect x="34" y="112" width="220" height="24" rx="8" class="k"/>
<path d="M48 236H240V294a20 20 0 0 1-20 20H68a20 20 0 0 1-20-20Z" class="soup"/><path d="M96 222c-12-14 12-24 0-40M144 222c-12-14 12-24 0-40M192 222c-12-14 12-24 0-40" class="v"/>
${g(144, 286, "样品 2 mL")}
${g(144, 354, "人工口腔", "b7")}${g(144, 388, "可密封，37 °C")}
<path d="M242 200H366" class="w" marker-end="url(#a)"/>${g(302, 186, "5 mL")}
<rect x="370" y="166" width="236" height="68" rx="10" class="b"/><path d="M388 200h204" class="dots"/><path d="M404 234v22h14l10-14 18 28 18-28 18 28 18-28 18 28 18-28 10 14h16v-22" class="heat"/>
${g(488, 354, "捕集膜", "b7")}${g(488, 388, "每秒升 4 °C，分子依次放出")}
<rect x="392" y="62" width="192" height="44" rx="10" class="ref"/><path d="M410 84h160" class="dots"/><path d="M488 108V160" class="w dash" marker-end="url(#a)"/>
<text x="600" y="82" class="n b7">参照膜</text><text x="600" y="114" class="n">存着合格那锅的气味</text>
<path d="M606 200H756" class="w" marker-end="url(#a)"/>
<rect x="760" y="166" width="120" height="68" rx="10" class="b"/><rect x="778" y="184" width="36" height="32" rx="4" class="k"/><rect x="826" y="184" width="36" height="32" rx="4" class="k"/>
${g(820, 354, "传感器", "b7")}${g(820, 388, "1–4 个")}
<path d="M880 200H964" class="w" marker-end="url(#a)"/><circle cx="998" cy="200" r="30" class="b"/><path d="M985 183l30 17-30 17z" class="k"/>${g(998, 354, "泵", "b7")}
</svg>`;
const rows = [
  [
    "同类对照",
    $(String.raw`\displaystyle\frac{S_x}{S_r}=\frac{k\,c_x^{\,n}}{k\,c_r^{\,n}}=\left(\frac{c_x}{c_r}\right)^{n}`),
    `参照存成分子，不存成数据。当场闻 3 次同种气体，偏差从 1.4–3.9 倍缩到 1.1–1.3 倍，没标定过的同型传感器也一样。${tag("数据")}`,
    "10 只新传感器，误差比标定过的高两成以上",
  ],
  [
    "捕集升温",
    $(String.raw`\displaystyle m\,V_g(T_p)=\frac{F}{\beta}\cdot\frac{RT_p^2}{\Delta H}`),
    `认释放温度，不认峰高。1 个传感器能分出约 4 个独立量，16 个直接测只有约 2 个。${tag("仿真")}`,
    "不加膜、只让传感器变温，也能分得一样多",
  ],
  [
    "加盐当标定",
    $(String.raw`\displaystyle \frac{\kappa_1}{\kappa_0}=\frac{g\,h(c_0+\Delta)}{g\,h(c_0)}\Rightarrow c_0`),
    `加盐前后各测一次电导，相除就消掉探头漂移。九成盐误差在 0.18 个百分点内；靠出厂标定，漂移三成时为 0.66。${tag("仿真")}`,
    "30 锅汤，九成误差大于 0.25 个百分点",
  ],
  [
    "多感官同测",
    $(String.raw`\displaystyle \frac{1}{\sigma^2}=\frac{1}{\sigma_1^2}+\frac{1}{\sigma_2^2}`),
    `电导、钠、pH、酸、鲜、折光同测一份样品，平均能发现 73% 的做菜失误；任何一种单独最多 51%。${tag("仿真")}`,
    "七类失误各做 10 份，发现率低于 60%",
  ],
  [
    "共用增益<i>台式版</i>",
    $(String.raw`\displaystyle \frac{S_g}{S_h}=\frac{s_g}{s_h}\cdot\frac{c_g}{c_h}`),
    `膜后加 1 米短柱和光离子化检测器（PID）。所有气味共用一个增益，两种稳定的标准气就够，气味谱可存成数据共享。50 种气味里看得到的峰从 2 个增加到 16 个。${tag("仿真")}`,
    "放在油炸锅旁 30 天，相对标准气漂移超过 10%",
  ],
];
const levels = [
  ["0 级　自己的记录", "称重、温度、相机、声音", "每道菜，不花耗材"],
  ["1 级　电导探头", "加盐前后各测一次", "每道菜，几秒"],
  ["2 级　一次性试片", "钠、钾、酸、鲜；加碱放出胺", "配方不明或可疑时"],
  ["3 级　气味比较", "捕集、升温、当场对照", "每天几批"],
];
const html = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>仿生人嗅觉与味觉：核心公式、方法与路径</title>
<link rel="stylesheet" href="node_modules/katex/dist/katex.min.css">${[400, 500, 700].map((w) => `<link rel="stylesheet" href="node_modules/@fontsource/noto-sans-sc/${w}.css">`).join("")}<link rel="stylesheet" href="node_modules/@fontsource/noto-serif-sc/900.css">
<style>@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;width:210mm;height:297mm;padding:9.5mm 14mm 7mm;font:400 9.1pt/1.5 "Noto Sans SC";color:#191919;display:flex;flex-direction:column;-webkit-print-color-adjust:exact}
header{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1.6pt solid #191919;padding-bottom:2.2mm}h1{font:900 17.5pt/1.2 "Noto Serif SC";margin:0}header span{color:#666;font-size:9pt}
.lead{font-size:10.6pt;font-weight:500;margin:2.4mm 0 .8mm;line-height:1.45}.key{color:#666;font-size:8pt;margin:0}h2{font:700 11.6pt/1.3 "Noto Sans SC";margin:2.6mm 0 .9mm}
ul,ol{margin:0;padding-left:4.6mm}li{margin:.5mm 0}b{font-weight:700}.katex{font-size:1.05em}
.tag{font-size:7pt;line-height:1;padding:.45mm 1.1mm;border-radius:1mm;margin-left:.8mm;white-space:nowrap;vertical-align:.25mm}.d{background:#dcebfb}.s{background:#ececec}.i{background:#fde6da}
.fig{display:grid;grid-template-columns:106mm 73mm;gap:3mm;margin:.5mm 0 1.5mm}svg{width:100%;display:block}.h{font:500 28px "Noto Sans SC";fill:#191919}.n{font:400 26px "Noto Sans SC";fill:#444}.m{text-anchor:middle}.b7{font-weight:700;fill:#191919}
.la,.lb{fill:none;stroke-width:5;stroke-linejoin:round;stroke-linecap:round}.la{stroke:#257de0}.lb{stroke:#f47230}.ax{stroke:#999;stroke-width:2;fill:none}
.b{fill:#fff;stroke:#191919;stroke-width:4}.k{fill:#191919}.w{stroke:#191919;stroke-width:4;fill:none}.w0{stroke:none}.v{fill:none;stroke:#999;stroke-width:4;stroke-linecap:round}.soup{fill:#fde0c8}.strip{fill:#257de0}.ref{fill:#fde0c8;stroke:#191919;stroke-width:4}.dots{stroke:#f47230;stroke-width:9;stroke-dasharray:.1 17;stroke-linecap:round;fill:none}.heat{fill:none;stroke:#f47230;stroke-width:4;stroke-linejoin:round}
.dash{stroke-dasharray:9 7}.lv{display:grid;grid-template-columns:repeat(4,1fr);gap:4.5mm;margin:.6mm 0 2.4mm}.lv div{border:.9pt solid #191919;border-radius:1.4mm;padding:1.2mm 1mm;text-align:center;font-size:8.4pt;line-height:1.5;position:relative}.lv b{display:block;font-size:9pt}.lv i{font-style:normal;color:#666;display:block}.lv div:nth-child(1){background:#f0f0f0}.lv div:nth-child(2),.lv div:nth-child(3){background:#e6f1fd}.lv div:nth-child(4){background:#fde9da}.lv div+div:before{content:"→";position:absolute;left:-4.2mm;top:4.4mm;font-size:10pt}table{border-collapse:collapse;width:100%;font-size:8.5pt;line-height:1.45;border-top:1.4pt solid #191919;border-bottom:1.4pt solid #191919}th{font-weight:700;text-align:left;border-bottom:.8pt solid #191919;padding:1mm 2mm 1mm 0}td{vertical-align:middle;padding:1.05mm 2.6mm 1.05mm 0;border-bottom:.5pt solid #ddd}tr:last-child td{border:0}td:first-child{font-weight:700}td:first-child i{display:block;font:400 8pt/1.3 "Noto Sans SC";color:#666}td .katex{font-size:1.02em;line-height:1.9}
.note{font-size:8.6pt;margin:1.8mm 0 0}footer{margin-top:auto;border-top:.5pt solid #ccc;padding-top:1.4mm;color:#777;font-size:7.8pt;display:flex;justify-content:space-between}</style></head><body>
<header><h1>仿生人嗅觉与味觉：核心公式、方法与路径</h1><span>2026年12月22日</span></header>
<p class="lead">思路：不造更灵敏的传感器，让机器人随时和合格样品当场比较。便宜的检测先做，对不上才去闻。</p>
<p class="key">${tag("数据")} 用公开数据检验过　${tag("仿真")} 模型计算　${tag("推断")} 逻辑推理，待实验</p>
<h2>一、现有方案为什么失效</h2><ul>
<li><b>堆传感器堆不出信息。</b>金属氧化物（MOX）传感器都靠同一种表面反应，16 个只相当于约 2 个独立量。${tag("数据")}</li>
<li><b>会漂移，会中毒。</b>油烟和硅氧烷改变基线和灵敏度。头两个月训练的模型，17 个月后识别率从 96% 降到 21–40%。${tag("数据")}</li>
<li><b>维护太贵。</b>反复标定要配气、要人工；液体参比电极怕油脂，蛋白受体泡久会失活。</li></ul>
<h2>二、新方案：分级检测，当场对照</h2>
<div class="lv">${levels.map((l) => `<div><b>${l[0]}</b>${l[1]}<i>${l[2]}</i></div>`).join("")}</div>
<div class="fig">${scheme}${chart}</div>
<table><colgroup><col style="width:21mm"><col style="width:40mm"><col style="width:83mm"><col></colgroup><tr><th>原理</th><th>核心公式</th><th>做法</th><th>出现这个结果就推翻</th></tr>${rows.map((r) => "<tr>" + r.map((c) => `<td>${c}</td>`).join("") + "</tr>").join("")}</table>
<h2>三、能不能做，做成什么 ${tag("推断")}</h2><ul>
<li><b>可行：</b>当比较器用，零件现成，但还没在食物上验证。<b>做不到：</b>闻一下就说出是什么，判定食品安全，测苦、辣、涩和口感。</li>
<li><b>分成两种产品：</b>先做<b>台式仪器</b>，给中央厨房和食品厂抽检，一次几分钟。<b>机器人</b>每道菜只做 0、1 级，可疑时才闻。</li>
<li><b>最大风险：</b>捕集膜约能加热 100 次，在空气里可能更少，其次是油污。所以每天只闻两批，约 10 天换一片。</li>
<li><b>量产：</b>不逐台标定，出厂测试约 3 分钟，模块先测好再组装。千台规模每台约 47–76 美元，多数零件未询价；台式版另加 PID，现在单只零售约 370–1 240 美元。</li></ul>
<h2>四、大模型会替代什么</h2><ul><li><b>会替代：</b>把信号写成文字、做报表。<b>难替代：</b>实测数据、参照配方和跨设备比对。硬件会变便宜，长期价值不在硬件。</li></ul>
<h2>五、落地路径</h2><ol><li><b>台架（约 10 周，2–3 人，材料几万元）：</b>先做最便宜的实验，哪个不过就改哪个模块。</li>
<li><b>台式样机（20–50 台，试用三个月）：</b>先去中央厨房和非药品发酵，那里天天重复同一种产品，最适合对照。</li>
<li><b>往后放：</b>机器人边做菜边闻，家用（油烟最重），巡检（先过防爆认证）。</li></ol>
<footer><span>技术简报 第 3 版 · 尚无实物实验，周期与成本为估算 · 推导、数据和判据见论文《把气味存成分子，而不是数据》</span><span>1 / 1</span></footer></body></html>`;
fs.writeFileSync("page.html", html);
const { chromium } = require("playwright");
const b = await chromium.launch();
const p = await b.newPage({ viewport: { width: 794, height: 1123 } });
await p.goto("file://" + process.cwd() + "/page.html");
await p.evaluate(() => document.fonts.ready);
console.log(
  await p.evaluate(() => ({
    body: document.body.scrollHeight,
    view: innerHeight,
    footerTop: document.querySelector("footer").getBoundingClientRect().top,
    lastOl: document.querySelector("ol").getBoundingClientRect().bottom,
  })),
);
await p.pdf({ path: "../brief_zh.pdf", width: "210mm", height: "297mm", printBackground: true, preferCSSPageSize: true });
await b.close();
