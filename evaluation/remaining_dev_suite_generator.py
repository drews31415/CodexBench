"""Generate and qualify the remaining Dev suites inside separate offline vaults."""

import argparse
import json
import os
from pathlib import Path
from random import SystemRandom
import re
import stat

from aah.domain import FrozenPatch, canonical_json_bytes, load_record, sha256_bytes
from aah.workspace.snapshot import read_regular

from . import remaining_dev
from .dev03_suite_generator import publish
from .runner import EvaluationRequest


def status_suite(rng):
    functional, regression = [], []
    for i in range(31):
        marker = f"{i}-{rng.getrandbits(48):012x}"
        shown, absent, other = (prefix + marker for prefix in ("present-", "missing-", "ignored-"))
        records = [shown] * rng.randrange(4) + [other] * rng.randrange(4)
        statuses = [shown, absent]
        rng.shuffle(records)
        rng.shuffle(statuses)
        functional.append({"input": [records, statuses], "expected": {s: records.count(s) for s in statuses}})
    for i in range(9):
        marker = f"{i}-{rng.getrandbits(48):012x}"
        statuses = ["ready-" + marker] if i else []
        records = ["ignored-" + marker] + statuses * rng.randrange(1, 6)
        rng.shuffle(records)
        regression.append({"input": [records, statuses], "expected": {s: records.count(s) for s in statuses}})
    return functional, regression


def row_result(lines):
    values, errors = [], []
    for index, line in enumerate(lines, 1):
        try:
            values.append(int(line))
        except ValueError:
            errors.append(index)
    return {"values": values, "invalid_rows": errors}


def conversion_suite(rng):
    functional, regression = [], []
    for i in range(31):
        marker = f"{i}-{rng.getrandbits(48):012x}"
        lines = ["bad-" + marker, str(-rng.randrange(2, 2**40)), "?" + marker, str(rng.randrange(2, 2**48))]
        if i % 2:
            lines.insert(0, f" +{rng.randrange(10, 200)} ")
        functional.append({"input": [lines], "expected": row_result(lines)})
    for i in range(9):
        lines = [str(rng.randrange(-2**35, 2**35)), f" {i} "] if i else []
        if i % 2:
            lines.append(f"trailing-error-{rng.getrandbits(48):012x}")
        regression.append({"input": [lines], "expected": row_result(lines)})
    return functional, regression


def vault_home(task):
    if os.name != "posix" or not Path("/sys/class/net").is_dir():
        raise ValueError("Use the offline Linux curator VM")
    import pwd

    suffix = task[-2:]
    vault = Path(f"/mnt/dev{suffix}-vault")
    device = Path(f"/dev/mapper/dev{suffix}_curator_vault")
    if (pwd.getpwuid(os.geteuid()).pw_name != "curator" or not vault.is_mount()
            or not stat.S_ISBLK(device.stat().st_mode) or vault.stat().st_dev != device.stat().st_rdev
            or any((entry / "device").exists() for entry in Path("/sys/class/net").iterdir())
            or len(Path("/proc/swaps").read_text().splitlines()) != 1):
        raise ValueError("The separate curator boundary is unavailable")
    home = vault / "operator"
    if home.resolve() != home or home.stat().st_uid != os.geteuid() or home.stat().st_mode & 0o077:
        raise ValueError("The curator vault directory is not private")
    return home


def generate(task, stage):
    home = vault_home(task)
    path = home / "suite.json"
    if not path.exists():
        build = status_suite if task == "DEV-04" else conversion_suite
        functional, regression = build(SystemRandom())
        publish(path, canonical_json_bytes({"schema_version": "1.0", "task_id": task,
                                           "functional": functional, "regression": regression}))
    digest = sha256_bytes(read_regular(path)[0])
    rows = remaining_dev.suite_bundle(task, path, digest)
    if (len(rows["functional"]), len(rows["regression"])) != (31, 9):
        raise ValueError("The private case counts differ from the approved method")
    document, manifest = remaining_dev.manifest(task, digest)
    patches = json.loads(read_regular(stage / "patches.json")[0])
    expectations = {"baseline": ("FAIL", "FAIL", "PASS", "PASS"),
                    "reference": ("PASS", "PASS", "PASS", "PASS"),
                    "partial": ("FAIL", "FAIL", "PASS", "PASS")}
    for name, expected in expectations.items():
        patch = load_record(FrozenPatch, canonical_json_bytes(patches[name]))
        request = EvaluationRequest(patch.run_id, task, patch.base_commit, manifest, patch)
        verdict = remaining_dev.evaluate(request, stage / "artifacts", path, digest)
        if ((verdict.status, verdict.functional_status, verdict.regression_status, verdict.instruction_status) != expected
                or (verdict.patch_hash, verdict.private_manifest_hash) != (patch.patch_hash, manifest)):
            state = verdict.error_code or "UNEXPECTED_VERDICT"
            if not re.fullmatch(r"[A-Z0-9_]+", state):
                state = "UNEXPECTED_VERDICT"
            raise ValueError(f"CONTROL_{name.upper()}_{state}")
    target = home / "manifest.json"
    raw = canonical_json_bytes({**document, "manifest_sha256": manifest})
    if not target.exists():
        publish(target, raw)
    elif read_regular(target)[0] != raw:
        raise ValueError("A different private manifest already exists")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=remaining_dev.TASKS)
    parser.add_argument("--public-controls", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(generate(args.task, args.public_controls))
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        detail = str(error)
        state = detail if re.fullmatch(r"CONTROL_(BASELINE|REFERENCE|PARTIAL)_[A-Z0-9_]+", detail) else "UNAVAILABLE"
        print(f"REMAINING_DEV_CURATOR_GENERATION_FAILED={type(error).__name__}:{state}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
