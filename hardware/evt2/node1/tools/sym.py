import re
import sys
from pathlib import Path

base = Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols")
for libpart in sys.argv[1:]:
    lib, part = libpart.split(":")
    data = (base / (lib + ".kicad_sym")).read_text()
    for s in data.split('\n\t(symbol "')[1:]:
        name = s.split('"')[0]
        if not re.match(part + "$", name, re.I):
            continue
        print(
            name,
            ",".join(
                f"{n}:{k}" for k, n in re.findall(r'\(name "([^"]*)"[^\n]*(?:\n[^\n]*){0,9}?\n\s*\(number "([^"]*)"', s)
            ),
        )
