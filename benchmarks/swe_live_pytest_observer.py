"""Emit test exception frames after a public baseline pytest invocation."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from traceback import walk_tb

import pytest


class FailureObserver:
    def __init__(self, root):
        self.root = root
        self.failures = []

    def pytest_exception_interact(self, call, report):
        if not isinstance(report, pytest.TestReport) or not report.failed or call.excinfo is None:
            return
        exc = call.excinfo.value
        frames = []
        for frame, lineno in walk_tb(exc.__traceback__):
            path = Path(frame.f_code.co_filename)
            if not path.is_absolute():
                continue
            try:
                relative_path = path.relative_to(self.root)
                if not path.is_file() or path.resolve(strict=True) != path:
                    continue
                digest = sha256(path.read_bytes()).hexdigest()
            except (OSError, ValueError):
                continue
            frames.append({"path": relative_path.as_posix(), "line": lineno, "sha256": digest})
        self.failures.append({"test_id": report.nodeid, "phase": report.when,
                              "error_type": type(exc).__name__, "frames": frames})


if __name__ == "__main__":
    marker, *pytest_args = sys.argv[1:]
    sys.argv[:] = [str(Path(pytest.__file__).with_name("__main__.py")), *pytest_args]
    observer = FailureObserver(Path.cwd())
    exit_code = pytest.main(pytest_args, plugins=[observer])
    print(marker + json.dumps(observer.failures), file=sys.stderr)
    sys.exit(exit_code)
