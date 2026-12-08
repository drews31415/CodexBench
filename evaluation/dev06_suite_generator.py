"""Build DEV-06 cases from its public specification inside the curator vault."""

import argparse
from fractions import Fraction
from itertools import product
import json
import os
from pathlib import Path
from random import Random, SystemRandom
import stat


ALIASES = {"C": "celsius", "F": "fahrenheit", "K": "kelvin"}
QUARTER_DEGREE_RANGES = {"C": range(-600, 1201), "F": range(-480, 2001), "K": range(40, 2801)}
VAULT = Path("/mnt/dev06-vault")
DEVICE = Path("/dev/mapper/dev06_curator_vault")


def expected(numerator: int, source: str, target: str) -> Fraction:
    """Convert exact quarter-degree values through absolute temperature."""
    value = Fraction(numerator, 4)
    if source == target:
        return value
    if source == "C":
        kelvin = value + Fraction(27315, 100)
    elif source == "F":
        kelvin = (value + Fraction(45967, 100)) * Fraction(5, 9)
    else:
        kelvin = value
    if target == "C":
        return kelvin - Fraction(27315, 100)
    if target == "F":
        return kelvin * Fraction(9, 5) - Fraction(45967, 100)
    return kelvin


def mixed_alias(unit: str, rng: Random) -> str:
    alias = ALIASES[unit]
    mask = rng.randrange(1, (1 << len(alias)) - 1)
    return "".join(char.upper() if mask & (1 << index) else char for index, char in enumerate(alias))


def build_suite(rng: Random) -> dict:
    pairs = list(product(ALIASES, repeat=2))
    functional, regression = [], []
    both_aliases = set(rng.sample(pairs, 4))
    for source, target in pairs:
        # Exclude input values used by the public smoke cases and leave their cases outside this suite.
        available = [value for value in QUARTER_DEGREE_RANGES[source] if value not in (0, 128, 400)]
        spellings = [
            (mixed_alias(source, rng), target),
            (source, mixed_alias(target, rng)),
            (source.lower(), target.lower()),
        ]
        if (source, target) in both_aliases:
            spellings.append((mixed_alias(source, rng), mixed_alias(target, rng)))
        baseline, *variants = rng.sample(available, len(spellings) + 1)
        regression.append({"input": [baseline / 4, source, target], "expected": float(expected(baseline, source, target))})
        for numerator, (from_name, to_name) in zip(variants, spellings, strict=True):
            functional.append({"input": [numerator / 4, from_name, to_name],
                               "expected": float(expected(numerator, source, target))})
    rng.shuffle(functional)
    rng.shuffle(regression)
    return {"schema_version": "1.0", "task_id": "DEV-06", "functional": functional, "regression": regression}


def self_test() -> None:
    assert expected(400, "C", "F") == 212
    assert expected(128, "F", "K") == Fraction(27315, 100)
    assert expected(-160, "F", "C") == -40
    assert expected(0, "K", "F") == Fraction(-45967, 100)
    for unit in ALIASES:
        assert expected(123, unit, unit) == Fraction(123, 4)
    suite = build_suite(Random(0))
    assert len(suite["functional"]) == 31 and len(suite["regression"]) == 9
    expected_pairs = set(product(ALIASES, repeat=2))
    symbols = {key.lower(): key for key in ALIASES} | {alias: key for key, alias in ALIASES.items()}
    for group in ("functional", "regression"):
        cases = suite[group]
        assert {(symbols[left.lower()], symbols[right.lower()]) for _, left, right in (case["input"] for case in cases)} == expected_pairs
        assert len({tuple(case["input"]) for case in cases}) == len(cases)


def generate_in_vault() -> None:
    if os.name == "nt":
        raise SystemExit("Run private generation in the unlocked curator VM.")
    import pwd

    user = pwd.getpwuid(os.geteuid()).pw_name
    try:
        device = DEVICE.stat()
        vault = VAULT.stat()
    except OSError as error:
        raise SystemExit("Unlock the curator vault before generating a suite.") from error
    if user != "curator" or not stat.S_ISBLK(device.st_mode) or not VAULT.is_mount() or vault.st_dev != device.st_rdev:
        raise SystemExit("The suite can only be generated on the mounted curator vault.")
    if any((interface / "device").exists() for interface in Path("/sys/class/net").iterdir()):
        raise SystemExit("Disconnect the VM network adapter before generating a suite.")
    home = VAULT / "operator"
    if home.is_symlink() or home.resolve() != home or home.stat().st_uid != os.geteuid():
        raise SystemExit("The curator directory is unavailable.")
    target = home / "suite.json"
    os.umask(0o077)
    suite = build_suite(SystemRandom())
    data = json.dumps(suite, allow_nan=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    # Publish the completed bytes atomically without replacing an existing suite.
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(dir=home, prefix=".suite-", delete=False) as temporary:
        temporary.write(data)
        temporary.flush()
        os.fsync(temporary.fileno())
    try:
        os.link(temporary.name, target)
    except FileExistsError:
        raise SystemExit("An existing suite is preserved. Run dev06-manifest to validate that suite.") from None
    finally:
        Path(temporary.name).unlink()
    print("Generated 31 functional and 9 regression cases in the vault.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="run public fixtures without creating a suite")
    if parser.parse_args().self_test:
        self_test()
        print("Public generator self-test passed.")
    else:
        generate_in_vault()


if __name__ == "__main__":
    main()
