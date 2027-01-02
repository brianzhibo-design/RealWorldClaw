import collections as c
import json
import sys

d = json.load(open("build/drc.json"))
for s in ["violations", "schematic_parity", "unconnected_items"]:
    t = d.get(s, [])
    print(s, len(t), c.Counter((a["severity"][0], a["type"]) for a in t).most_common(16))
    idx = 0
    for a in t:
        if (sys.argv[1:] and a["type"] not in sys.argv[1:]) or (
            not sys.argv[1:] and (idx >= 6 or a["severity"] != "error")
        ):
            continue
        print(a["type"], a["description"][:90], *[i["description"][:85] for i in a["items"]][:2])
        idx += 1
