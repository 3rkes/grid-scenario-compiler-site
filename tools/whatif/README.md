# Feeder What-If: how the data is made

The tool at `/whatif/` is static. Every number comes from the Grid engine
(`3rkes/grid-scenario-compiler`, ADR 0014 customer snapshot recipe, results version 2 with regulator and capacitor state from ADR 0015, engine PR #115) run on the
pinned reference container (`python@sha256:44ff437b...`, Debian 13, CPython 3.12.14, seven
hash-locked OpenDSS wheels), with no network.

1. `python tools/public_feeders.py fetch SRC` (engine repo) pins the public feeders by SHA-256.
   The IEEE 123 `BusCoords.dat` (same electricdss-tst commit, SHA-256
   `0b409c0e5d99f365c0140bf38280c1d64932032f1ecb8ef83ae54d4ed0d2716f`) is used for drawing only.
2. `precompute.py` runs `gsc run`, `gsc replay`, `gsc diff` for every bus, kind and size, against a
   policy drafted by `gsc policy` (one for generation, one for load). Output: `whatif/data/FEEDER.json`.
3. `topology.py` extracts the drawing (bus positions, edges): `whatif/data/FEEDER.topology.json`.
   Each point also records `nh`/`nl` (new high/low voltage findings) and `cc` (changed regulator taps and capacitor steps as `[device, "r"|"c", before, after, tap_pu]`).
4. `featured.py` (specs in `featured-specs.json`; `"package": false` ships the report only) builds the downloadable studies (`gsc run`, `verify`, `replay`, `diff`, `report`),
   requires a second run to be byte-identical, and requires the package ID to equal the sweep's.
5. `check.py` validates the shipped data and links (runs in CI).

Findings within 0.002 pu (voltage) or 1% (current) of a limit are flagged *marginal*: IEEE 123 has
nodes that sit on the 1.05 pu limit before any change, so tiny additions cross it by rounding.
