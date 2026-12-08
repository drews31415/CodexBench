"""Materialize each X1 track A task's public baseline from its repository source.

Every task directory ``<TASK_ID>/`` holds ``task.json`` and ``base/public_checks/``. The rest of
``base/`` is generated here from ``repos/<repo_id>/``: all repository files are copied byte for
byte, and ``README.md`` gets a final section with the task text. Run ``python -m
benchmarks.x1_track_a.build`` after changing a repository; ``preflight`` fails when a base has
drifted from what this function produces.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPOS = ROOT / "repos"
PUBLIC_CHECKS = "public_checks"
TASK_SECTION = "\n## 현재 과제\n\n{task}\n\n필수 지침: {mandatory}\n"


def task_dirs(root: Path = ROOT) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / "task.json").is_file())


def load_spec(task_dir: Path) -> dict:
    return json.loads((task_dir / "task.json").read_bytes().decode("utf-8"))


def repo_files(repo_dir: Path) -> dict[str, bytes]:
    """Relative POSIX path -> bytes for every regular file of a repository source."""
    files = {}
    for path in sorted(repo_dir.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"symlink in repository source: {path}")
        if path.is_file() and "__pycache__" not in path.parts:
            files[path.relative_to(repo_dir).as_posix()] = path.read_bytes()
    return files


def expected_base(task_dir: Path, repos: Path = REPOS) -> dict[str, bytes]:
    """Every file ``base/`` must hold, public checks included."""
    spec = load_spec(task_dir)
    files = repo_files(repos / spec["repo_id"])
    if any(name.startswith(PUBLIC_CHECKS + "/") for name in files):
        raise ValueError("repository sources must not contain public checks")
    readme = files.get("README.md", b"").decode("utf-8")
    files["README.md"] = (readme + TASK_SECTION.format(task=spec["task"], mandatory=spec["mandatory_text"])).encode("utf-8")
    checks = task_dir / "base" / PUBLIC_CHECKS
    for path in sorted(checks.glob("*.py")):
        files[f"{PUBLIC_CHECKS}/{path.name}"] = path.read_bytes()
    return files


def build(task_dir: Path, repos: Path = REPOS) -> None:
    base = task_dir / "base"
    wanted = expected_base(task_dir, repos)
    for child in base.iterdir():
        if child.name == PUBLIC_CHECKS:
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    for name, body in wanted.items():
        if name.startswith(PUBLIC_CHECKS + "/"):
            continue
        target = base / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)


def main(argv: list[str]) -> int:
    wanted = set(argv)
    for task_dir in task_dirs():
        if not wanted or task_dir.name in wanted:
            build(task_dir)
            print("BUILT", task_dir.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
