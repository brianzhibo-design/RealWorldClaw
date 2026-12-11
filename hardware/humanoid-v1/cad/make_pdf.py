"""把设计说明、计算书从 Markdown 排成 A4 PDF（本机 Chrome 无界面打印）。python make_pdf.py"""
import html, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
DOCS = [("design-notes.md", "RWC-H1-SM-001", "设计说明"), ("calc/calc-report.md", "RWC-H1-JS-001", "计算书")]

def inline(s):
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return s

def md2html(md):
    out, lines, i = [], md.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells): rows.append(cells)
                i += 1
            t = "<table><thead><tr>" + "".join(f"<th{' class=nw' if len(c) <= 6 else ''}>{inline(c)}</th>" for c in rows[0]) + "</tr></thead><tbody>"
            t += "".join("<tr>" + "".join(f"<td{' class=nw' if len(c) <= 6 else ''}>{inline(c)}</td>" for c in r) + "</tr>" for r in rows[1:]) + "</tbody></table>"
            out.append(t); continue
        m = re.match(r"(#{1,4}) (.*)", ln)
        if m: out.append(f"<h{len(m.group(1))}>{inline(m.group(2))}</h{len(m.group(1))}>"); i += 1; continue
        if re.match(r"\s*(\d+\.|-) ", ln):
            tag = "ol" if re.match(r"\s*\d+\.", ln) else "ul"; items = []
            while i < len(lines) and re.match(r"\s*(\d+\.|-) ", lines[i]):
                items.append(re.sub(r"\s*(\d+\.|-) ", "", lines[i], count=1)); i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>"); continue
        if ln.strip():
            para = [ln]; i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"(#|\||\s*(\d+\.|-) )", lines[i]): para.append(lines[i]); i += 1
            out.append("<p>" + "<br>".join(inline(p) for p in para) + "</p>"); continue
        i += 1
    return "\n".join(out)

CSS = """
@page { size: A4; margin: 22mm 20mm 20mm 25mm;
  @top-left { content: "RealWorldClaw"; font: 8pt 'Songti SC'; color: #555; }
  @top-right { content: var(--doc); font: 8pt 'Songti SC'; color: #555; }
  @bottom-center { content: "第 " counter(page) " 页 / 共 " counter(pages) " 页"; font: 8pt 'Songti SC'; color: #555; } }
body { font-family: 'Songti SC', 'STSong', serif; font-size: 10.5pt; line-height: 1.65; color: #111; }
h1 { font-size: 18pt; font-weight: 600; margin: 0 0 4mm; padding-bottom: 3mm; border-bottom: 1.2pt solid #111; }
h2, h3 { break-after: avoid; page-break-after: avoid; }
h2 { font-size: 13pt; font-weight: 600; margin: 7mm 0 2mm; }
h3 { font-size: 11pt; font-weight: 600; margin: 5mm 0 1.5mm; }
p { margin: 0 0 2.4mm; text-align: justify; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; font-size: 9pt; line-height: 1.45; page-break-inside: auto; }
th { border-top: 1pt solid #111; border-bottom: 0.6pt solid #111; text-align: left; font-weight: 600; padding: 1.4mm 2mm; }
td { border-bottom: 0.3pt solid #999; padding: 1.2mm 2mm; vertical-align: top; }
tr { page-break-inside: avoid; } .nw { white-space: nowrap; }
ol, ul { margin: 0 0 3mm; padding-left: 6mm; } li { margin-bottom: 1mm; }
code { font-family: Menlo, monospace; font-size: 8.5pt; }
.meta { font-size: 9pt; color: #444; margin-bottom: 6mm; }
"""

for src, num, title in DOCS:
    md = open(os.path.join(ROOT, src), encoding="utf-8").read()
    body = md2html(md)
    doc = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>{num} {title}</title>
<style>:root{{--doc:"{num} {title} · 设计稿，未实测"}} {CSS.replace("var(--doc)", '"' + num + " " + title + ' · 设计稿，未实测"')}</style></head>
<body><div class="meta">文件编号 {num} · 版本 A · 2026-12 · 设计稿，未试制、未实测</div>{body}</body></html>"""
    hp = os.path.join(HERE, "build", f"{num}.html"); open(hp, "w", encoding="utf-8").write(doc)
    pdf = os.path.join(ROOT, os.path.dirname(src), f"{num}_{title}.pdf")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", "file://" + hp],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    print("WROTE", pdf)
