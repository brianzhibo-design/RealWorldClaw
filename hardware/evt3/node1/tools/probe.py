import sys
import pcbnew as p
import glob
import os

base = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"
for s in sys.argv[1:]:
    f = glob.glob(base + "/*/" + s + ".kicad_mod")
    if not f:
        print(s, "not found")
        continue
    fp = p.FootprintLoad(os.path.dirname(f[0]), os.path.basename(f[0])[:-10])
    print(f[0].split("footprints/")[-1])
    box = fp.GetBoundingBox(False, False)
    print([round(p.ToMM(i), 2) for i in [box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom()]])
    print(
        " ".join(
            (pad.GetNumber() or "*") + ":" + ",".join(str(round(p.ToMM(i), 3)) for i in pad.GetPosition())
            for pad in fp.Pads()
        )
    )
