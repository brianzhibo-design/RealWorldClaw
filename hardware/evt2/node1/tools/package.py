from pathlib import Path
import hashlib
import zipfile
import re

files = [Path("README.md"), Path(".gitignore")]
for d in ["design", "tools", "eda", "docs", "output"]:
    for p in sorted(Path(d).rglob("*")):
        if (
            not p.is_file()
            or "__pycache__" in p.parts
            or p.name.startswith(".")
            or p.suffix in [".pyc", ".kicad_prl"]
            or p.name.endswith("~")
        ):
            continue
        if p.name in ["SHA256SUMS", "Node1-RevB-Review.zip"]:
            continue
        files.append(p)
for p in [
    Path("README.md"),
    Path("docs/嘉立创询价与放行.md"),
    Path("docs/从打样到开箱可用.md"),
    Path("output/quote-HOLD/README.md"),
]:
    for rel in re.findall(r"\]\(([^)]*)\)", p.read_text()):
        if not rel.startswith(("http", "file:", "#")):
            assert (p.parent / rel).exists(), (p, rel)
sums = Path("output/review/SHA256SUMS")
sums.write_text("".join(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + str(p) + "\n" for p in files))
files.append(sums)
zfile = Path("output/Node1-RevB-Review.zip")
with zipfile.ZipFile(zfile, "w", zipfile.ZIP_DEFLATED) as z:
    for p in files:
        z.write(p, "Node1-RevB/" + str(p))
with zipfile.ZipFile(zfile) as z:
    assert z.testzip() is None
    assert all(z.read("Node1-RevB/" + str(p)) == p.read_bytes() for p in files)
print(len(files), "files", zfile, zfile.stat().st_size)
