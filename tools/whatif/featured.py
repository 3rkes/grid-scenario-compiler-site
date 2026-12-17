"""Build the downloadable featured studies with the pinned Grid engine.

    python featured.py FEEDERS_JSON SWEEP_DIR SRC WORK OUT_DIR

FEEDERS_JSON (featured-specs.json) lists {feeder, kind, bus, kw, title, summary, package?}; package false ships the report only. For each: run, verify, replay, diff,
report, then run again and require identical bytes and the package ID the sweep recorded.
"""

import json
import shutil
import sys
from pathlib import Path

import precompute as P


def main(specs_path, sweep_dir, src, work, out):
    specs = json.loads(Path(specs_path).read_text())
    sweep = {f: json.loads((Path(sweep_dir) / f"{f}.json").read_text()) for f in {s["feeder"] for s in specs}}
    work, out = Path(work), Path(out)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    out.mkdir(parents=True, exist_ok=True)
    prepared = {}
    result = []
    for spec in specs:
        feeder, kind = spec["feeder"], spec["kind"]
        if feeder not in prepared:
            (work / feeder).mkdir()
            prepared[feeder] = P.prepare(feeder, Path(src), work / feeder)
        _, cands, studies, _ = prepared[feeder]
        cand = next(c for c in cands if c["bus"] == spec["bus"])
        study = work / f"{feeder}-{kind}-{spec['bus']}-{spec['kw']}"
        shutil.copytree(studies[kind], study)
        case = study / "cases" / "scenario.json"
        doc = json.loads(case.read_text())
        doc["delta"] = P.delta(cand["bus"], cand["kv"], kind, spec["kw"])
        case.write_bytes(P.canonical(doc))
        name = f"{feeder}-{kind}-bus{spec['bus']}-{spec['kw']}kw"
        pkg = out / f"{name}.gsc.zip"
        status, ident, err = P.gsc("run", study / "study.json", "--out", pkg)
        assert status == 0, err
        recorded = next(p for p in sweep[feeder]["points"]
                        if (p["bus"], p["kind"], p["kw"]) == (spec["bus"], kind, spec["kw"]))
        assert ident == recorded["id"], f"{name}: sweep id {recorded['id']} != {ident}"
        status, verified, err = P.gsc("verify", pkg, "--expect-id", ident)
        assert status == 0 and verified == ident, err
        rep = work / f"{name}.replay"
        status, _, err = P.gsc("replay", pkg, "--out", rep)
        assert status == 0, err
        diff = out / f"{name}.diff.json"
        status, _, err = P.gsc("diff", rep / "baseline.json", rep / "scenario.json",
                               "--policy", study / "policy.json", "--replay-package", pkg,
                               "--replay-evidence", rep / "replay-evidence.json", "--out", diff)
        assert status in (0, 6), err
        status, _, err = P.gsc("report", diff, "--out", out / f"{name}.html")
        assert status == 0, err
        again = work / f"{name}.again.zip"
        status, again_id, err = P.gsc("run", study / "study.json", "--out", again)
        assert status == 0 and again_id == ident and again.read_bytes() == pkg.read_bytes(), name
        mb = round(pkg.stat().st_size / 1e6, 1)
        files = {"package": f"data/studies/{pkg.name}", "report": f"data/studies/{name}.html",
                 "diff": f"data/studies/{diff.name}"}
        entry = {k: v for k, v in spec.items() if k != "package"}
        if spec.get("package") is False:
            # Large package: ship the report and diff only, and say so on the page.
            pkg.unlink()
            del files["package"]
            entry["note"] = f"Report only. The package is {mb:g} MB and is available on request."
        result.append({**entry, "id": ident, "mb": mb, "files": files})
        print("ok", name, ident)
    (out / "featured.json").write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
