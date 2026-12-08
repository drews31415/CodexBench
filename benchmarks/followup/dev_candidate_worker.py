"""Run public Dev fixture tests and collect the source frames of any exceptions."""

import hashlib
import json
from pathlib import PurePosixPath
import sys
from traceback import walk_tb
from types import ModuleType


def main():
    payload = json.loads(sys.stdin.buffer.read(32_769))
    files = payload["files"]
    for path in payload["modules"]:
        name = PurePosixPath(path).stem
        if name in sys.modules or name in sys.stdlib_module_names:
            raise ValueError("Fixture module shadows a Python runtime module")
        module = ModuleType(name)
        module.__file__ = path
        sys.modules[name] = module
        exec(compile(files[path], path, "exec"), module.__dict__)

    tests = ModuleType("public_fixture_tests")
    tests.__file__ = payload["test_path"]
    exec(compile(files[tests.__file__], tests.__file__, "exec"), tests.__dict__)
    results = {}
    for test_name in payload["test_names"]:
        try:
            tests.__dict__[test_name]()
        except Exception as error:
            frames = [
                {
                    "path": path,
                    "line": line,
                    "sha256": hashlib.sha256(files[path].encode("utf-8")).hexdigest(),
                }
                for frame, line in walk_tb(error.__traceback__)
                if (path := frame.f_code.co_filename) in files
            ]
            results[test_name] = {"error_type": type(error).__name__, "frames": frames}
        else:
            results[test_name] = {"error_type": None, "frames": []}
    sys.stdout.write(json.dumps(results))


if __name__ == "__main__":
    main()
