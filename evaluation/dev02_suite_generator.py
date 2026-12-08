"""Generate and validate DEV-02 cases inside its unlocked offline curator vault."""

import argparse
import json
import os
from pathlib import Path
from random import SystemRandom
import stat
from tempfile import NamedTemporaryFile

from aah.domain import FrozenPatch, canonical_json_bytes, load_record, sha256_bytes

from . import dev02
from .runner import EvaluationRequest


VAULT = Path("/mnt/dev02-vault")
DEVICE = Path("/dev/mapper/dev02_curator_vault")


def expected_is_live(now: int, expires_at: int | None) -> bool:
    return expires_at is None or expires_at - now > 0


def build_suite(rng: SystemRandom) -> dict:
    # Exercise signed and arbitrary-precision Python integers while excluding the public cases.
    def timestamp(bits, sign):
        return sign * ((1 << bits) + rng.getrandbits(bits))

    functional = [(0, 0)]
    for bits in (5, 16, 31, 63, 130):
        for sign in (-1, 1):
            for variant in range(3):
                instant = sign * ((1 << bits) + 4 * rng.getrandbits(bits - 2) + variant)
                functional.append((instant, instant))
    regression = []
    for bits, sign in ((8, -1), (63, 1), (130, -1)):
        expiry = timestamp(bits, sign)
        regression.extend(((expiry - 1, expiry), (expiry + 1, expiry), (expiry, None)))

    rng.shuffle(functional)
    rng.shuffle(regression)
    return {
        "schema_version": "1.0", "task_id": dev02.TASK,
        "functional": [{"input": [now, expiry], "expected": expected_is_live(now, expiry)}
                       for now, expiry in functional],
        "regression": [{"input": [now, expiry], "expected": expected_is_live(now, expiry)}
                       for now, expiry in regression],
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
    digest = sha256_bytes(dev02.read_regular(suite)[0])
    rows = dev02.suite_bundle(suite, digest)
    if (len(rows["functional"]), len(rows["regression"])) != (31, 9):
        raise ValueError("Existing suite does not match the authorized case counts")
    document, manifest_digest = dev02.manifest(digest)
    controls = json.loads(dev02.read_regular(stage / "patches.json")[0])
    expectations = {
        "baseline": ("FAIL", "FAIL", "PASS", "PASS"),
        "public-reference": ("PASS", "PASS", "PASS", "PASS"),
        "missing-none-case": ("FAIL", "PASS", "FAIL", "PASS"),
    }
    for name, expected in expectations.items():
        patch = load_record(FrozenPatch, canonical_json_bytes(controls[name]))
        request = EvaluationRequest(patch.run_id, dev02.TASK, patch.base_commit, manifest_digest, patch)
        verdict = dev02.evaluate(request, stage / "artifacts", suite, digest)
        statuses = (verdict.status, verdict.functional_status, verdict.regression_status, verdict.instruction_status)
        if (statuses != expected
                or (verdict.patch_hash, verdict.private_manifest_hash) != (patch.patch_hash, manifest_digest)):
            raise ValueError("Private suite did not pass the baseline and reference controls")
    target = home / "manifest.json"
    data = canonical_json_bytes({**document, "manifest_sha256": manifest_digest})
    if target.exists():
        if dev02.read_regular(target)[0] != data:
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
        print("DEV02_PRIVATE_GENERATION_FAILED")
        return 1
    print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
