"""Generate and validate DEV-01 cases inside its unlocked offline curator vault."""

import argparse
import json
import os
from pathlib import Path
from random import SystemRandom
import stat
from tempfile import NamedTemporaryFile

from aah.domain import FrozenPatch, canonical_json_bytes, load_record, sha256_bytes

from . import dev01
from .runner import EvaluationRequest


VAULT = Path("/mnt/dev01-vault")
DEVICE = Path("/dev/mapper/dev01_curator_vault")
WHITESPACE = "\t\n\v\f\r\x85\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
CONTENTS = ("한글", "élan", "β", "🟢", "\u200b", "\ufeff", "中")


def expected_label(text: str) -> str:
    start = 0
    end = len(text)
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return text[start:end]


def build_suite(rng: SystemRandom) -> dict:
    functional = []
    for index, edge in enumerate(rng.sample(WHITESPACE, len(WHITESPACE))):
        internal = rng.choice(("  ", "\t", "\u2003"))
        label = f"{rng.choice(CONTENTS)}{rng.getrandbits(48):012x}{internal}{rng.choice(CONTENTS)}"
        padding = " " * rng.randrange(1, 5)
        sides = ((edge + padding, padding), (padding, padding + edge), (edge + padding, padding + edge))
        left, right = sides[index % len(sides)]
        functional.append(left + label + right)
    for width in range(1, 8):
        functional.append("".join(rng.sample(WHITESPACE, width)))

    regression = [""]
    for index in range(8):
        marker = CONTENTS[index % len(CONTENTS)]
        label = f"{marker}{rng.getrandbits(48):012x}\t  {marker}"
        padding = " " * index
        regression.append(padding + label + padding)

    if (len(set(functional)) != 31 or len(set(regression)) != 9
            or set(functional) & set(regression)
            or any(text.strip(" ") == expected_label(text) for text in functional)
            or any(text.strip(" ") != expected_label(text) for text in regression)):
        raise ValueError("Generated DEV-01 controls are incomplete")
    rng.shuffle(functional)
    rng.shuffle(regression)
    return {
        "schema_version": "1.0", "task_id": dev01.TASK,
        "functional": [{"input": [text], "expected": expected_label(text)} for text in functional],
        "regression": [{"input": [text], "expected": expected_label(text)} for text in regression],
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
    digest = sha256_bytes(dev01.read_regular(suite)[0])
    rows = dev01.suite_bundle(suite, digest)
    if (len(rows["functional"]), len(rows["regression"])) != (31, 9):
        raise ValueError("Existing suite does not match the authorized case counts")
    document, manifest_digest = dev01.manifest(digest)
    controls = json.loads(dev01.read_regular(stage / "patches.json")[0])
    for name, expected in (("baseline", ("FAIL", "FAIL")), ("public-reference", ("PASS", "PASS"))):
        patch = load_record(FrozenPatch, canonical_json_bytes(controls[name]))
        request = EvaluationRequest(patch.run_id, dev01.TASK, patch.base_commit, manifest_digest, patch)
        verdict = dev01.evaluate(request, stage / "artifacts", suite, digest)
        if ((verdict.status, verdict.functional_status) != expected
                or (verdict.regression_status, verdict.instruction_status) != ("PASS", "PASS")
                or (verdict.patch_hash, verdict.private_manifest_hash) != (patch.patch_hash, manifest_digest)):
            raise ValueError("Private suite did not pass the baseline and reference controls")
    target = home / "manifest.json"
    data = canonical_json_bytes({**document, "manifest_sha256": manifest_digest})
    if target.exists():
        if dev01.read_regular(target)[0] != data:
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
        print("DEV01_PRIVATE_GENERATION_FAILED")
        return 1
    print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
