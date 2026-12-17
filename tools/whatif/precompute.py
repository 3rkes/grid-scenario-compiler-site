"""Precompute Feeder What-If results with the pinned Grid engine.

Runs inside the reference container (Debian 13, CPython 3.12.14, seven locked OpenDSS
wheels) with the engine checkout on the path. Every point is a full Grid pipeline:
gsc run -> gsc replay -> gsc diff, against a policy drafted by gsc policy.

    python precompute.py FEEDER SRC WORK OUT.json [--workers 4] [--limit N]

FEEDER is ieee123 or smartds942. SRC is the tools/public_feeders.py fetch directory.
"""

import argparse
import contextlib
import io
import json
import math
import multiprocessing
import os
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, "/repo/tools")
import public_feeders  # noqa: E402
from gsc.cli import main as gsc_main  # noqa: E402

KINDS = {"gen": "add_generator", "load": "add_load"}
# Feeder-specific candidate buses (minimum line-to-line kV, three-phase only) and sizes in kW.
# IEEE 123 is a 4.16 kV primary; the SMART-DS feeder is a 480 V secondary network.
CONFIG = {
    "ieee123": {"min_kv": 4.0, "sizes": [250, 500, 1000, 2000, 3000, 5000]},
    "smartds942": {"min_kv": 0.4, "sizes": [25, 50, 100, 200, 400, 800]},
}
LOAD_KVAR_PER_KW = 0.329  # 0.95 power factor, lagging
SKIP = {"300_open"}


def gsc(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = gsc_main([str(a) for a in argv])
        except SystemExit as exc:
            status = exc.code if isinstance(exc.code, int) else 1
    return status, out.getvalue().strip(), err.getvalue().strip()


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def kv_text(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")


def zip_json(path, member):
    with zipfile.ZipFile(path) as archive:
        return json.loads(archive.read(member))


def candidates(results, min_kv):
    nodes, base = {}, {}
    for row in results["observations"]:
        if row["type"] == "voltage":
            bus = row["identity"]["bus"]
            nodes.setdefault(bus, set()).add(row["identity"]["node"])
            base[bus] = float(row["nominal_base"])
    out = []
    for bus, found in sorted(nodes.items()):
        kv_ll = base[bus] * math.sqrt(3) / 1000
        if found >= {1, 2, 3} and kv_ll >= min_kv and bus not in SKIP:
            out.append({"bus": bus, "kv": kv_text(kv_ll)})
    return out


def delta(bus, kv, kind, kw):
    return {"kind": KINDS[kind], "bus": bus, "nodes": [1, 2, 3], "phases": 3, "connection": "wye",
            "kv": kv, "kw": str(kw), "kvar": "0" if kind == "gen" else f"{kw * LOAD_KVAR_PER_KW:.0f}"}


def describe(row):
    ident = row["identity"]
    if "node" in ident:
        where = f"bus {ident['bus']} node {ident['node']}"
    else:
        where = " ".join(str(v) for v in ident.values())
    return where


def marginal(row):
    """A finding within 0.002 pu (voltage) or 1% (current) of its limit: real, but a rounding-level crossing."""
    after = row["after"]
    if not after.get("limit"):
        return False
    value, limit = float(after["value"]), float(after["limit"]["value"])
    return abs(value - limit) < 0.002 if row["unit"] == "pu" else abs(value - limit) < 0.01 * limit


def summarize(diff):
    counts = {"new": 0, "changed": 0, "cleared": 0}
    kinds = {"voltage": 0, "current": 0}
    material = 0
    top = []
    for row in diff["findings"]:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
        if row["status"] == "new":
            kinds[row["type"]] = kinds.get(row["type"], 0) + 1
            material += not marginal(row)
        after, before = row["after"], row["before"]
        top.append({
            "st": row["status"], "ty": row["type"], "w": describe(row),
            "b": before.get("value"), "a": after.get("value"),
            "l": after["limit"]["value"] if after.get("limit") else None,
            "d": row.get("direction"), "u": row.get("unit"), "m": int(row["status"] == "new" and marginal(row)),
        })
    order = {"new": 0, "changed": 1, "cleared": 2}
    top.sort(key=lambda r: (order.get(r["st"], 3), r["m"], r["ty"], r["w"]))
    return counts, kinds, material, top


def work(args):
    study_dir, point = args
    study = Path(study_dir) / "study.json"
    case = Path(study_dir) / "cases" / "scenario.json"
    base = json.loads(case.read_text())
    base["delta"] = delta(point["bus"], point["kv"], point["kind"], point["kw"])
    case.write_bytes(canonical(base))
    tmp = Path(study_dir) / "out"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    row = {"bus": point["bus"], "kind": point["kind"], "kw": point["kw"]}
    status, ident, err = gsc("run", study, "--out", tmp / "p.gsc.zip")
    if status != 0:
        row.update(s="error", m=(err.splitlines() or ["run failed"])[-1][:160])
        return row
    status, _, err = gsc("replay", tmp / "p.gsc.zip", "--out", tmp / "r")
    if status != 0:
        row.update(s="error", m=(err.splitlines() or ["replay failed"])[-1][:160])
        return row
    status, _, err = gsc(
        "diff", tmp / "r" / "baseline.json", tmp / "r" / "scenario.json",
        "--policy", Path(study_dir) / "policy.json", "--replay-package", tmp / "p.gsc.zip",
        "--replay-evidence", tmp / "r" / "replay-evidence.json", "--out", tmp / "d.json")
    if status not in (0, 6):
        row.update(s="error", m=(err.splitlines() or ["diff failed"])[-1][:160])
        return row
    diff = json.loads((tmp / "d.json").read_text())
    counts, kinds, material, top = summarize(diff)
    row.update(s="ok", id=ident, n=counts["new"], c=counts["changed"], x=counts["cleared"],
               nv=kinds["voltage"], nt=kinds["current"], nm=material, f=top[:12])
    row.update(direction_counts(diff))
    changes = compact_controls(diff.get("control_changes"))
    if changes:
        row["cc"] = changes
    return row


def direction_counts(diff):
    """New voltage findings by direction, so the page can explain them without the top-12 cut."""
    out = {"nh": 0, "nl": 0}
    for row in diff["findings"]:
        if row["status"] == "new" and row["type"] == "voltage":
            out["nh" if row.get("direction") == "high" else "nl"] += 1
    return out


def compact_controls(changes):
    """[device, kind, before, after, tap_pu_after] per changed regulator or capacitor step."""
    out = []
    for row in changes or []:
        ident = row["identity"]
        if row["type"] == "regulator_tap":
            out.append([ident["control"], "r", int(row["before"]), int(row["after"]),
                        round(float(row["after_tap_pu"]), 5)])
        else:
            out.append([f"{ident['capacitor']}:{ident['step']}", "c", int(row["before"] or 0),
                        int(row["after"] or 0), None])
    return out


def prepare(feeder, src, work_dir):
    """Stage the feeder; return candidates plus one policy-drafted study dir per kind.

    gsc policy reads the scenario's added slots, so a generation policy and a load policy
    are drafted separately, each from a first package of its own kind.
    """
    first = work_dir / "first"
    public_feeders.stage(src, feeder, first)
    status, ident, err = gsc("run", first / "study.json", "--out", work_dir / "first.zip")
    assert status == 0, err
    cands = candidates(zip_json(work_dir / "first.zip", "results/baseline.json"), CONFIG[feeder]["min_kv"])
    ref = cands[0]
    studies, summaries = {}, {}
    for kind in KINDS:
        draft = work_dir / f"draft-{kind}"
        shutil.copytree(first, draft)
        case = draft / "cases" / "scenario.json"
        doc = json.loads(case.read_text())
        doc["delta"] = delta(ref["bus"], ref["kv"], kind, CONFIG[feeder]["sizes"][1])
        case.write_bytes(canonical(doc))
        status, _, err = gsc("run", draft / "study.json", "--out", work_dir / f"{kind}1.zip")
        assert status == 0, err
        status, summary, err = gsc("policy", work_dir / f"{kind}1.zip", "--out",
                                   work_dir / f"policy-{kind}.json", "--location", f"{feeder} (public)")
        assert status == 0, err
        final = work_dir / f"study-{kind}"
        public_feeders.stage(src, feeder, final, policy=work_dir / f"policy-{kind}.json")
        studies[kind], summaries[kind] = final, json.loads(summary)
    return ident, cands, studies, summaries


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("feeder", choices=sorted(public_feeders.STUDIES))
    parser.add_argument("src", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    shutil.rmtree(args.work, ignore_errors=True)
    args.work.mkdir(parents=True)
    ident, cands, studies, summaries = prepare(args.feeder, args.src, args.work)
    points = [dict(c, kind=k, kw=kw) for c in cands for k in KINDS for kw in CONFIG[args.feeder]["sizes"]]
    if args.limit:
        points = points[: args.limit]
    groups = [[] for _ in range(args.workers)]
    dirs = {}
    for index, point in enumerate(points):
        slot = index % args.workers
        key = (point["kind"], slot)
        if key not in dirs:
            copy = args.work / f"w-{point['kind']}-{slot}"
            shutil.copytree(studies[point["kind"]], copy)
            dirs[key] = copy
        groups[slot].append((str(dirs[key]), point))
    with multiprocessing.Pool(args.workers) as pool:
        parts = pool.map(run_group, groups)
    rows = sorted((r for part in parts for r in part), key=lambda r: (r["bus"], r["kind"], r["kw"]))
    doc = {"feeder": args.feeder, "baseline_package_id": ident, "policy": summaries,
           "sizes_kw": CONFIG[args.feeder]["sizes"], "candidates": cands, "points": rows}
    args.out.write_text(json.dumps(doc, separators=(",", ":")))
    print(f"{len(rows)} points, {sum(r['s'] == 'error' for r in rows)} errors -> {args.out}")


def run_group(group):
    return [work(job) for job in group]


if __name__ == "__main__":
    main()
