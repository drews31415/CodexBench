"""Return bounded observations of a submitted function on case inputs."""

import json
from pathlib import PurePosixPath
import sys


def run_cases(payload, load_modules):
    sources = payload["sources"]
    modules = payload["modules"]
    entry = payload["entry"]
    load_modules(sources, modules, entry)
    function = getattr(sys.modules[PurePosixPath(modules[-1]).stem], entry)
    observations = []
    for args in payload["inputs"]:
        before = json.dumps(args, sort_keys=True, allow_nan=False)
        try:
            value = function(*args)
        except Exception as error:
            value, error_type = None, type(error).__name__
        else:
            error_type = None
        try:
            unchanged = json.dumps(args, sort_keys=True, allow_nan=False) == before
        except (TypeError, ValueError):
            unchanged = False
        observations.append({"value": value, "error_type": error_type, "input_unchanged": unchanged})
    return observations


def observe(load_modules):
    raw = sys.stdin.buffer.read(32_769)
    if len(raw) > 32_768:
        return 2
    try:
        results = run_cases(json.loads(raw), load_modules)
        encoded = json.dumps(results, allow_nan=False)
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return 2
    if len(encoded) > 16_384:
        return 2
    sys.stdout.write(encoded)
    return 0
