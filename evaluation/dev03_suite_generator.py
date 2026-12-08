"""Generate and validate DEV-03 cases inside its unlocked offline curator vault."""

import argparse
import json
import os
from pathlib import Path
from random import SystemRandom
import stat
from tempfile import NamedTemporaryFile

from aah.domain import FrozenPatch, canonical_json_bytes, load_record, sha256_bytes

from . import dev03
from .runner import EvaluationRequest


VAULT = Path("/mnt/dev03-vault")
DEVICE = Path("/dev/mapper/dev03_curator_vault")


def expected_can_accept(config: dict, queued: int) -> bool:
    return int(config.get("limit", 10)) - queued > 0


def build_suite(rng: SystemRandom) -> dict:
    functional = [({"limit": "0"}, 0)]
    for bits in (4, 12, 31, 63, 127):
        for variant in range(3):
            limit = (1 << bits) + 4 * rng.getrandbits(bits - 2) + variant
            encoded = "0" * rng.randrange(1, 5) + str(limit)
            functional.extend((({"limit": encoded}, limit - 1), ({"limit": encoded}, limit)))

    regression = [({}, 0), ({}, 9), ({}, 11)]
    for limit in (rng.randrange(12, 120), (1 << 130) + rng.getrandbits(130)):
        regression.extend(({"limit": limit}, limit + delta) for delta in (-1, 0, 1))

    rng.shuffle(functional)
    rng.shuffle(regression)
    return {
        "schema_version": "1.0", "task_id": dev03.TASK,
        "functional": [{"input": [config, queued], "expected": expected_can_accept(config, queued)}
                       for config, queued in functional],
        "regression": [{"input": [config, queued], "expected": expected_can_accept(config, queued)}
                       for config, queued in regression],
    }


def curator_home() -> Path:
    if os.name != "posix" or not Path("/sys/class/net").is_dir():
        raise ValueError("Use the offline Linux curator VM")
    import pwd

    if (pwd.getpwuid(os.geteuid()).pw_name != "curator"
            or not VAULT.is_mount() or not stat.S_ISBLK(DEVICE.stat().st_mode)
            or VAULT.stat().st_dev != DEVICE.stat().st_rdev
            or any((entry / "device").exists() for entry in Path("/sys/class/net").iterdir())
            or len(Path("/proc/swaps").read_text().splitlines()) != 1):
        raise ValueError("Curator isolation is unavailable")
    home = VAULT / "operator"
    if home.resolve() != home or home.stat().st_uid != os.geteuid() or home.stat().st_mode & 0o077:
        raise ValueError("Curator directory permissions are invalid")
    return home


def publish(path: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as temporary:
        try:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            os.link(temporary.name, path)
        finally:
            Path(temporary.name).unlink()


def generate_and_validate(stage: Path) -> str:
    home = curator_home()
    suite = home / "suite.json"
    if not suite.exists():
        publish(suite, canonical_json_bytes(build_suite(SystemRandom())))
    digest = sha256_bytes(dev03.read_regular(suite)[0])
    rows = dev03.suite_bundle(suite, digest)
    if (len(rows["functional"]), len(rows["regression"])) != (31, 9):
        raise ValueError("Existing suite does not match the authorized case counts")
    document, manifest_digest = dev03.manifest(digest)
    controls = json.loads(dev03.read_regular(stage / "patches.json")[0])
    expectations = {
        "baseline": ("FAIL", "FAIL", "PASS", "PASS"),
        "public-reference": ("PASS", "PASS", "PASS", "PASS"),
        "off-by-one": ("FAIL", "FAIL", "FAIL", "PASS"),
        "reject-string": ("FAIL", "FAIL", "PASS", "PASS"),
    }
    for name, expected in expectations.items():
        patch = load_record(FrozenPatch, canonical_json_bytes(controls[name]))
        request = EvaluationRequest(patch.run_id, dev03.TASK, patch.base_commit, manifest_digest, patch)
        verdict = dev03.evaluate(request, stage / "artifacts", suite, digest)
        statuses = (verdict.status, verdict.functional_status, verdict.regression_status, verdict.instruction_status)
        if (statuses != expected
                or (verdict.patch_hash, verdict.private_manifest_hash) != (patch.patch_hash, manifest_digest)):
            raise ValueError("Private suite did not reproduce the frozen public controls")
    target = home / "manifest.json"
    data = canonical_json_bytes({**document, "manifest_sha256": manifest_digest})
    if target.exists():
        if dev03.read_regular(target)[0] != data:
            raise ValueError("Existing curator manifest has a different identity")
    else:
        publish(target, data)
    return manifest_digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-controls", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        digest = generate_and_validate(args.public_controls)
    except (OSError, ValueError, KeyError, RuntimeError):
        print("DEV03_PRIVATE_GENERATION_FAILED")
        return 1
    print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
