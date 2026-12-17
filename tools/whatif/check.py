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
        else:
            where = f"{feeder}: {p['bus']} {p['kind']} {p['kw']}"
            if not (isinstance(p.get("nh"), int) and isinstance(p.get("nl"), int)):
                fail(f"{where}: missing new high/low voltage counts")
            for c in p.get("cc", []):
                ok = (len(c) == 5 and isinstance(c[0], str) and c[1] in ("r", "c")
                      and isinstance(c[2], int) and isinstance(c[3], int) and c[2] != c[3]
                      and (c[4] is None) == (c[1] == "c"))
                if not ok:
                    fail(f"{where}: malformed control change {c}")

featured = json.loads((ROOT / "whatif/data/featured.json").read_text())
if not featured:
    fail("no featured studies")
for item in featured:
    if "package" not in item["files"] and not item.get("note"):
        fail(f"featured {item['title']}: no package and no reason given")
    for key, rel in item["files"].items():
        if not (ROOT / "whatif" / rel).is_file():
            fail(f"featured {item['title']}: missing {key} {rel}")

for page in ("whatif", "utilities", "consultants", "reviewers", "verify"):
    html = (ROOT / page / "index.html").read_text()
    for href in re.findall(r'href="([^"#:${}]+)"', html):
        target = (ROOT / page / href).resolve()
        if not (target.is_file() or (target / "index.html").is_file()):
            fail(f"{page}: broken link {href}")

print("\n".join(errors) or "whatif data ok")
sys.exit(1 if errors else 0)

# The verify page must stay offline: no external script, no network call except the demo fetches.
verify = (ROOT / "verify/index.html").read_text()
if re.search(r'<script[^>]+src=', verify):
    fail("verify page loads an external script")
calls = re.findall(r'fetch\(([^)]*)\)', verify)
if any("../whatif/" not in c for c in calls):
    fail("verify page fetches something other than the example package")
