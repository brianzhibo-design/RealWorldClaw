"""草图用的画图小工具：SVG，单位 mm，一页 A4 横向。"""
W, H = 297, 210
INK, SOFT, BLUE, BLUE0, ORG, ORG0, GRY, LINE = "#191919", "#666666", "#1f6fc4", "#e6f1fe", "#c8541a", "#fde8da", "#f1f1f1", "#9a9a9a"
out = []


def rect(x, y, w, h, fill="white", st=INK, sw=.35, r=0, dash=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{st}" stroke-width="{sw}"{d}/>')


def circ(x, y, r, fill="white", st=INK, sw=.3):
    out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{st}" stroke-width="{sw}"/>')


def line(*p, st=INK, sw=.3, dash="", arrow="", close=False, fill="none"):
    pts = " ".join(f"{a},{b}" for a, b in p)
    d = f' stroke-dasharray="{dash}"' if dash else ""
    m = (' marker-end="url(#a)"' if "e" in arrow else "") + (' marker-start="url(#a)"' if "s" in arrow else "")
    out.append(f'<{"polygon" if close else "polyline"} points="{pts}" fill="{fill}" stroke="{st}" stroke-width="{sw}"{d}{m}/>')


def text(x, y, s, size=3.1, fill=INK, a="start", b=False, lh=1.45):
    weight = ' font-weight="700"' if b else ""
    for k, t in enumerate(s.split("\n")):
        out.append(f'<text x="{x}" y="{y + k * size * lh:.2f}" font-size="{size}" fill="{fill}" text-anchor="{a}"'
                   f'{weight}>{t}</text>')


def dim(x1, y1, x2, y2, s, off=1.2):
    """尺寸线：水平或竖直。"""
    line((x1, y1), (x2, y2), st=SOFT, sw=.2, arrow="se")
    if y1 == y2:
        text((x1 + x2) / 2, y1 - off, s, 2.8, SOFT, "middle")
    else:
        text(x1 - off, (y1 + y2) / 2 + 1, s, 2.8, SOFT, "end")


def call(x, y, tx, ty, s, a="start"):
    line((x, y), (tx, ty), st=SOFT, sw=.2)
    circ(x, y, .45, SOFT, SOFT, 0)
    text(tx + (1 if a == "start" else -1), ty + 1, s, 2.9, INK, a)


def box(x, y, w, h, title, sub="", fill="white", dash=""):
    rect(x, y, w, h, fill, r=1.2, dash=dash)
    n = len(sub.split("\n")) if sub else 0
    y0 = y + h / 2 - n * 2.05 + 1.1
    text(x + w / 2, y0, title, 3.3, INK, "middle", True)
    if sub:
        text(x + w / 2, y0 + 4.4, sub, 2.8, SOFT, "middle")


def page(title, n, total, tag):
    if out:
        out.append("</svg>")
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}">'
               f'<defs><marker id="a" viewBox="0 0 6 6" refX="5.6" refY="3" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse">'
               f'<path d="M0,0.8 L6,3 L0,5.2 z" fill="{SOFT}"/></marker></defs>')
    text(12, 14, title, 5.6, b=True)
    text(285, 14, f"{tag} · 第 {n} 页，共 {total} 页", 2.9, SOFT, "end")
    line((12, 18), (285, 18), st=LINE, sw=.25)
    text(12, 204, "概念草图：没有打样，没有实测，不能照此生产。橙色 = 要等实测才能定。", 2.9, ORG)


def save(path, title):
    out.append("</svg>")
    html = ('<!doctype html><html lang="zh"><meta charset="utf-8"><title>' + title + "</title><style>@page{size:297mm 210mm;margin:0}"
            'body{margin:0;background:#fff}svg{display:block;page-break-after:always;font-family:"Noto Sans CJK SC","Noto Sans SC",sans-serif}'
            "svg:last-child{page-break-after:auto}</style>" + "\n".join(out) + "</html>")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
