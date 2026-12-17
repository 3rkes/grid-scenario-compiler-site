"""Extract a drawable topology (bus positions and edges) from the staged public feeders.

    python topology.py SRC OUT_DIR

Reads only the pinned model files and the coordinate files; writes OUT_DIR/FEEDER.topology.json.
Buses without published coordinates sit at the mean of their placed neighbours.
"""

import json
import math
import re
import sys
from pathlib import Path

FEEDERS = {
    "ieee123": {"files": ["IEEE123Master.dss", "IEEE123Regulators.DSS"], "coords": "BusCoords.dat"},
    "smartds942": {"files": ["Lines.dss", "Transformers.dss"], "coords": "Buscoords.dss"},
}


def bus_name(token):
    return token.split(".")[0].lower()


def statements(text):
    """OpenDSS statements, one per logical line, with ~ continuations joined."""
    logical = []
    for raw in text.splitlines():
        line = raw.split("!")[0].strip()
        if line.startswith("~") and logical:
            logical[-1] += " " + line[1:]
        elif line:
            logical.append(line)
    return logical


def edges_from(text):
    edges = []
    for line in statements(text):
        low = line.lower()
        if low.startswith("new line."):
            a = re.search(r"bus1=(\S+)", low)
            b = re.search(r"bus2=(\S+)", low)
            if a and b:
                kind = "switch" if re.search(r"switch=(y|yes|true)", low) else "line"
                edges.append((bus_name(a.group(1)), bus_name(b.group(1)), kind))
        elif low.startswith("new transformer."):
            multi = re.search(r"buses=\[([^\]]*)\]", low)
            if multi:
                names = [bus_name(t) for t in multi.group(1).replace(",", " ").split()]
            else:
                names = [bus_name(m) for m in re.findall(r"\bbus=(\S+)", low)]
            names = list(dict.fromkeys(names))
            if len(names) >= 2:
                edges.append((names[0], names[1], "transformer"))
    return edges


def main(src, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    for feeder, spec in FEEDERS.items():
        root = src / feeder
        edges = []
        for name in spec["files"]:
            edges += edges_from((root / name).read_text())
        coords = {}
        for line in (root / spec["coords"]).read_text().splitlines():
            parts = line.replace(",", " ").split()
            if len(parts) >= 3:
                try:
                    coords[parts[0].lower()] = (float(parts[1]), float(parts[2]))
                except ValueError:
                    pass
        buses = sorted({b for e in edges for b in e[:2]})
        if feeder == "smartds942":  # lon/lat to a local planar approximation
            lat0 = sum(y for _, y in coords.values()) / len(coords)
            scale = math.cos(math.radians(lat0))
            coords = {b: (x * scale, y) for b, (x, y) in coords.items()}
        pos = {b: coords[b] for b in buses if b in coords}
        adjacency = {b: [] for b in buses}
        for a, b, _ in edges:
            adjacency[a].append(b)
            adjacency[b].append(a)
        for _ in range(60):
            for b in buses:
                if b not in pos:
                    near = [pos[n] for n in adjacency[b] if n in pos]
                    if near:
                        pos[b] = (sum(p[0] for p in near) / len(near), sum(p[1] for p in near) / len(near))
        placed = [b for b in buses if b in pos]
        xs, ys = [pos[b][0] for b in placed], [pos[b][1] for b in placed]
        x0, y0 = min(xs), min(ys)
        span = max(max(xs) - x0, max(ys) - y0) or 1.0
        nodes = {b: [round((pos[b][0] - x0) / span, 4), round(1 - (pos[b][1] - y0) / span, 4)] for b in placed}
        doc = {"feeder": feeder, "nodes": nodes,
               "edges": [[a, b, k] for a, b, k in edges if a in nodes and b in nodes]}
        (out_dir / f"{feeder}.topology.json").write_text(json.dumps(doc, separators=(",", ":")))
        print(feeder, len(nodes), "buses placed of", len(buses), "|", len(doc["edges"]), "edges")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
