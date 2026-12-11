"""Public export of track B Main (DL-045, G5): the slot table and the agents' frozen patches.

Read-only and model-free. Writes to ``docs/submission/data/track_b/``:

- ``slots.csv``: one row per frozen slot. It has the condition, the run outcome, the independent
  verdict status, the observed tokens, the turns and the recoveries.
- ``patches/<slot_id>.diff``: each run's frozen patch as a unified diff against the public base.
- ``manifest.json``: SHA-256 of every exported file, the freeze and analysis hashes, and the
  licenses of the sources.

Nothing from the curator kit is exported: no hidden tests, gold patches, test IDs or calibration.
Raw agent transcripts, command output, egress records and credentials stay in ``results/``.
Re-running on the same inputs gives identical bytes.

    python -m analysis.track_b_public_export [--check]
"""

import argparse
import base64
import csv
import difflib
import io
import json
from pathlib import Path
import sys

from aah.domain import canonical_json_bytes, sha256_bytes
from aah.workspace.patch import verified_bytes
from analysis import track_b_main_analysis as tba

ROOT = tba.ROOT
OUT = ROOT / "docs" / "submission" / "data" / "track_b"
FIELDS = ("slot_id", "repetition", "task_id", "condition", "run_id", "stop_reason", "public_check_status",
          "evaluation_status", "evaluation_error_code", "disposition", "y", "model_tokens", "turns",
          "recoveries_delivered", "runtime_ms", "changed_files", "patch_sha256")
SOURCES = {
    "dataset": "SWE-bench-Live/SWE-bench-Live revision babb27e45e072219195db7a744bbf0d3c1a36e56 (MIT)",
    "repositories": {"sqllineage": "MIT", "sphinx": "BSD-2-Clause", "geopandas": "BSD-3-Clause", "conan": "MIT"},
}
NOTE = ("Exploratory: 8 tasks x A-E x 3, one operator approved every step, no independent cross-review (G4 "
        "skipped). Independent verdicts use the dataset's hidden tests run by a separate curator session.")


def _text(data):
    try:
        return data.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError:
        return None


def unified_diff(patch, artifacts):
    parts = []
    for change in sorted(patch["changes"], key=lambda c: c["path"]):
        path = change["path"]
        before = verified_bytes(artifacts, "blobs", change["before_hash"]) if change.get("before_hash") else b""
        content = change.get("content")
        after = base64.b64decode(content) if content is not None else b""
        old, new = _text(before), _text(after)
        a = f"a/{path}" if change.get("before_hash") else "/dev/null"
        b = f"b/{path}" if content is not None else "/dev/null"
        header = f"diff --git a/{path} b/{path}\n"
        if old is None or new is None:
            parts.append(header + f"Binary files {a} and {b} differ\n")
            continue
        body = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                       for line in difflib.unified_diff(old, new, a, b))
        parts.append(header + body)
    return "".join(parts).encode("utf-8")


def build():
    table, _, _ = tba.rows()
    closing = {json.loads(l)["slot_id"]: json.loads(l)
               for l in (tba.RESULTS / "slots.jsonl").read_text(encoding="utf-8").splitlines()
               if json.loads(l)["status"] in ("LIVE_RUN_RECORDED", "REVIEW_REQUIRED")}
    files, records = {}, []
    for row in table:
        entry = closing[row["slot_id"]]
        run = ROOT / entry["output_dir"] / entry["run_id"]
        report = json.loads((run / "report.json").read_text(encoding="utf-8"))
        frozen = report["frozen_patch"]
        verdict_path = tba.RESULTS / "verdicts" / f"{entry['run_id']}.json"
        verdict = json.loads(verdict_path.read_text(encoding="utf-8"))
        patch = json.loads(verified_bytes(run / "artifacts", "patches", frozen["patch_hash"]))
        diff = unified_diff(patch, run / "artifacts")
        files[f"patches/{row['slot_id']}.diff"] = diff
        records.append({
            "slot_id": row["slot_id"], "repetition": row["repetition"], "task_id": row["task_id"],
            "condition": row["condition"], "run_id": entry["run_id"], "stop_reason": report["stop_reason"],
            "public_check_status": report["public_check_status"], "evaluation_status": verdict["status"],
            "evaluation_error_code": verdict["error_code"] or "", "disposition": row["disposition"],
            "y": "" if row["y"] is None else row["y"], "model_tokens": row["model_tokens"],
            "turns": report["turns_used"], "recoveries_delivered": report["recoveries_delivered"],
            "runtime_ms": report["elapsed_ms"], "changed_files": len(frozen["changed_paths"]),
            "patch_sha256": sha256_bytes(diff)})
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    files["slots.csv"] = buffer.getvalue().encode("utf-8")
    analysis = tba.RESULTS / "analysis" / "analysis.json"
    files["manifest.json"] = canonical_json_bytes({
        "schema_version": "1.0", "experiment_id": "aah-track-b-main-v1", "freeze_sha256": tba.FREEZE_SHA256,
        "analysis_sha256": sha256_bytes(analysis.read_bytes()), "note": NOTE, "sources": SOURCES,
        "files": {name: sha256_bytes(data) for name, data in sorted(files.items())}})
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with the exported files, write nothing")
    args = parser.parse_args(argv)
    files = build()
    if args.check:
        stale = sorted(n for n, d in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != d)
        extra = sorted(p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file()
                       and p.relative_to(OUT).as_posix() not in files)
        print("TRACK_B_PUBLIC_EXPORT", "REPRODUCED" if not stale and not extra else f"DIFFERS {stale + extra}")
        return 0 if not stale and not extra else 1
    for name, data in files.items():
        target = OUT / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print("TRACK_B_PUBLIC_EXPORT", len(files), sha256_bytes(files["manifest.json"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
