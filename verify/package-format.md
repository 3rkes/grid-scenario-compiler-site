# ErkGrid study package format (`.gsc.zip`), version 1

This page is the public contract for a study package. It is written so that someone can build a verifier from it without reading ErkGrid code. `tools/spec_check.py` (in the ErkGrid engine repository) is one: it imports nothing from `gsc` and recomputes the package ID of the four published example packages. This page is the contract; the engine repository holds the decision records behind it. Status: stable for version 1. A change to any rule below is a new schema version.

## What a package is

A package holds one study: a feeder model, two cases (baseline and scenario), the policy that decides what counts as a violation, the pinned solver runtime, and the two results the solver produced. Anyone with the package and its package ID can check that nothing changed, and can rerun it.

## Files

A stored (uncompressed) ZIP with no directories, no comments, no extra fields, and these members only:

| Path | Content |
|---|---|
| `manifest.json` | the manifest below; not listed in its own inventory |
| `cases/baseline.json`, `cases/scenario.json` | `gsc.case` records: id, role, typed change (`delta`, or null for baseline) and solver settings |
| `model/...` | every file the solver reads, as given, byte for byte, in nested folders |
| `policy/member.json` | `gsc.policy`: the explicit criteria and limits |
| `runtime/member.json` | `gsc.runtime`: platform, interpreter, wheel hashes and the native engine identity |
| `results/baseline.json`, `results/scenario.json` | `gsc.results`: node voltages, element currents and, in version 2, regulator and capacitor state |

Paths are POSIX, case-sensitive, never absolute, never contain `\`, `:`, `.`/`..` segments or control characters, and no two paths may differ only by case.

## Canonical JSON

Every JSON file the format defines is stored as canonical bytes: UTF-8, no byte order mark, no trailing newline, object keys sorted by Unicode code point at every level, `,` and `:` with no spaces, non-ASCII characters written as themselves, no `NaN` or infinity, and no duplicate keys. Numbers a solver produced are decimal **strings** in their shortest form so that no JSON number rounding is involved.

## Manifest

```json
{"schema":"gsc.study-package","version":1,
 "model":{"recipe":"...","revision":"...","source_entry":{"path":"model/...","sha256":"..."},"executed_entry":{...}},
 "assumptions":[{"id":"...","value":"...","unit":"...","source":"..."}],
 "case_definitions":[{"id":"baseline","role":"baseline","definition":{"path":"cases/baseline.json","sha256":"..."}}, {"id":"scenario",...}],
 "policy":{"path":"policy/member.json","sha256":"..."},
 "runtime":{"path":"runtime/member.json","sha256":"..."},
 "members":[{"path":"cases/baseline.json","bytes":346,"sha256":"..."}, ...],
 "expected_results":[{"case_id":"baseline","result":{"path":"results/baseline.json","sha256":"..."}}, {...}]}
```

Rules: exactly two cases, baseline first; `members` lists every other file, sorted by path in code point order, with byte length and lowercase hex SHA-256; each reference (`{path, sha256}`) must point at a member whose SHA-256 is identical; every member outside `model/` must be referenced exactly once; unknown keys are refused.

## Package ID

`package_id = SHA-256(manifest.json bytes)`, lowercase hex. The manifest carries no ID of its own. Because the manifest lists the hash of every other file, changing any byte of any file changes the ID. The ZIP container (member order, timestamps) is not part of the identity.

Verification, in order: the manifest equals its own canonical re-encoding; the ZIP's members are exactly the inventory plus `manifest.json`; each member's length and SHA-256 match; every reference matches; then the checks below. Compare the computed ID with an ID you received **separately** from the package.

## Effective input

For each case, `effective_input_sha256 = SHA-256(canonical({"schema":"gsc.effective-input","version":1,"model":<manifest model>,"model_members":<inventory rows whose path starts with model/>,"assumptions":<manifest assumptions>,"case_definition":<that case's manifest entry>}))`. Each result file records the value for its case in `effective_input_sha256`, which binds the result to the exact inputs.

## Runtime lock

`runtime/member.json` embeds `engine.fingerprint`. Remove that one key, canonicalize the rest and hash it: the result must equal the embedded value, and must equal `runtime_fingerprint` in both results. A solver run is only comparable if its measured runtime has the same fingerprint.

## Versions

`schema` names the record and `version` is an integer. A reader refuses a schema or version it does not know. `gsc.study-package` is at version 1. `gsc.results` is at version 1 (voltage and current observations only) or version 2 (the same plus a `controls` array of regulator taps and capacitor steps, ADR 0015). Version 1 packages stay valid and replayable. New optional information is added only as a new field of a new version, never by changing the meaning of an existing field.

## Worked example

Check the shipped example [`ieee123-load-bus108-2000kw.gsc.zip`](https://github.com/3rkes/grid-scenario-compiler-site/raw/main/whatif/data/studies/ieee123-load-bus108-2000kw.gsc.zip) (a 2 MW load on the IEEE 123-bus feeder):

```
$ python tools/spec_check.py ieee123-load-bus108-2000kw.gsc.zip
ok   00fb9ea4297105edc1bf4a4dfb7c9bcb2e508e6588513793d5225acc2eebee94 ieee123-load-bus108-2000kw.gsc.zip
```

The package has 11 files: the manifest, two cases, four model files, the policy, the runtime lock and two results. The ID above is the SHA-256 of its 2,539-byte manifest. (These example packages predate `gsc.results` version 2, so their IDs differ from a rebuild with a current engine; both verify.)

## What the format does not claim

A valid package proves the bytes are the ones that were studied and, with the pinned runtime, that the stored results can be reproduced. It does not prove the feeder model is right, the policy is the utility's, or an engineer approved the study. Sign-off is a separate record.
