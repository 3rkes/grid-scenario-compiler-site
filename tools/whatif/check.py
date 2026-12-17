"""Validate the shipped Feeder What-If data and links. Run from the repository root."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
errors = []


def fail(message):
    errors.append(message)


for feeder in ("ieee123", "smartds942"):
    sweep = json.loads((ROOT / "whatif/data" / f"{feeder}.json").read_text())
    topo = json.loads((ROOT / "whatif/data" / f"{feeder}.topology.json").read_text())
    buses = {c["bus"] for c in sweep["candidates"]}
    if not buses <= set(topo["nodes"]):
        fail(f"{feeder}: candidates without positions: {sorted(buses - set(topo['nodes']))}")
    expected = len(buses) * 2 * len(sweep["sizes_kw"])
    if len(sweep["points"]) != expected:
        fail(f"{feeder}: {len(sweep['points'])} points, expected {expected}")
    for p in sweep["points"]:
        if p["s"] != "ok":
            fail(f"{feeder}: {p['bus']} {p['kind']} {p['kw']} did not solve: {p.get('m')}")
        elif not re.fullmatch(r"[0-9a-f]{64}", p["id"]) or p["nm"] > p["n"]:
            fail(f"{feeder}: malformed point {p['bus']} {p['kind']} {p['kw']}")

featured = json.loads((ROOT / "whatif/data/featured.json").read_text())
if not featured:
    fail("no featured studies")
for item in featured:
    for key, rel in item["files"].items():
        if not (ROOT / "whatif" / rel).is_file():
            fail(f"featured {item['title']}: missing {key} {rel}")

for page in ("whatif", "utilities", "consultants", "reviewers"):
    html = (ROOT / page / "index.html").read_text()
    for href in re.findall(r'href="([^"#:${}]+)"', html):
        target = (ROOT / page / href).resolve()
        if not (target.is_file() or (target / "index.html").is_file()):
            fail(f"{page}: broken link {href}")

print("\n".join(errors) or "whatif data ok")
sys.exit(1 if errors else 0)
