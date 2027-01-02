"""Visualization copy only. Fill missing 3D bodies with envelopes, never used for fit checks or fabrication."""

from pathlib import Path
import subprocess

target = Path("build/illustration").resolve()
target.mkdir(exist_ok=True)
steel = ".68 .71 .73"
graphite = ".08 .09 .1"
board = ".08 .22 .19"
au = ".93 .67 .22"


def box(x, y, z, w, d, h, col=steel, obj="Box"):
    def v(*a):
        return " ".join(str(round(i / 2.54, 5)) for i in a)

    shape = (
        "Box { size " + v(w, d, h) + " }"
        if obj == "Box"
        else "Cylinder { radius " + v(w / 2) + " height " + v(d) + " }"
    )
    return (
        "Transform { translation "
        + v(x, -y, z + h / 2)
        + " children [ Shape { appearance Appearance { material Material { diffuseColor "
        + col
        + " specularColor .3 .3 .3 shininess .32 } } geometry "
        + shape
        + " } ] }\n"
    )


bodies = {
    "U1": box(0, 0, 0, 18, 19.2, 0.8, board)
    + box(0, 1.5, 0.8, 15.4, 14.5, 2.3)
    + box(-7.2, -7.7, 0.8, 2.6, 2.6, 1.1, au),
    "U300": box(0, 0, 0, 15.8, 17.7, 0.7, graphite) + box(0, 0, 0.7, 15, 16.9, 1.7),
    "J1": box(0, 0, 0, 29.5, 8.1, 7.8, graphite)
    + box(0, -4, 4.65, 25.8, 0.25, 1, au)
    + box(0, -4, 5.65, 27, 0.3, 1, "0.025 0.025 0.03"),
    "J400": box(4.44, 6.61, 0, 16.04, 21.3, 13.5)
    + box(4.44, 17.27, 1.8, 12.2, 0.12, 9, graphite)
    + box(4.44, 17.28, 10.8, 5, 0.12, 1.6, graphite)
    + box(-1.3, 17.29, 11.3, 2.4, 0.12, 1.2, ".23 .68 .32")
    + box(10.1, 17.29, 11.3, 2.4, 0.12, 1.2, au),
    "J301": box(0, 0, 0, 11.7, 14, 0.6, graphite) + box(0, 0, 0.6, 11.2, 13.8, 0.9),
    "BT1": box(1.625, -1.2, 0.4, 12.5, 2, 12.5, steel, "Cylinder"),
    "U8": box(0, 0, 0, 1.5, 2, 0.55, graphite),
    "D301": box(0, 0, 0, 1.2, 1.6, 0.55, graphite),
    "U303": box(0, 0, 0, 3, 3, 0.8, graphite),
}
s = Path("eda/Node1.kicad_pcb").read_text()
for ref, body in bodies.items():
    f = target / (ref + ".wrl")
    f.write_text("#VRML V2.0 utf8\n" + body)
    pos = s.index('(property "Reference" "' + ref + '"')
    end = s.index("\n\t)", pos)
    model = '\n\t\t(model "' + str(f) + '" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
    start = s.find("\n\t\t(model ", pos, end)
    s = s[: (start if start != -1 else end)] + model + s[end:]
board = target / "illustration.kicad_pcb"
board.write_text(s)
cli = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
subprocess.run(
    [
        cli,
        "pcb",
        "render",
        "--width",
        "1880",
        "--height",
        "1450",
        "--zoom",
        "1.025",
        "--rotate",
        "18,0,11",
        "--quality",
        "high",
        "--background",
        "opaque",
        "-o",
        "output/Node1-Preview.png",
        str(board),
    ],
    check=True,
)
