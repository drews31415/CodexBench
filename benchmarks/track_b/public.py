"""Track B public inputs (DL-044 B2): the curator's public records, bound to the candidate registry.

``b2_public/`` holds only what the curator's instructions allow to leave the kit: one public
reproduction test per task and its record. Every record is checked against the registry (base
commit, image digest, dataset revision), its own file hash and the instructions hash before use.
"""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess

from aah.domain import ContractError
from aah.runtime.container_checks import PytestCheck
from aah.runtime.container_overlay import blob_id, image_environment

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = Path(__file__).with_name("b2_public")
REGISTRY = ROOT / "configs/followup/swe-bench-live-candidates.json"
INSTRUCTIONS = ROOT / "docs/project/TRACKB_B2_CURATOR_INSTRUCTIONS.md"
INSTRUCTIONS_SHA256 = "e51c77d39858d04365baa33d9ca0cf8e827706bd253699d5b4556a9050200249"
DATASET_REVISION = "babb27e45e072219195db7a744bbf0d3c1a36e56"
REPRO_TIMEOUT_MS = 120_000
REGRESSION_TIMEOUT_MS = 600_000
# Curator PASS records not used in track B, with the reason (user decision, DL-044 B2).
EXCLUDED = {"SWELIVE-P02": "base tree has tracked symlinks; the common workspace snapshot refuses links"}
# Images whose /testbed ships with uncommitted changes to tracked files: the expected git blob IDs.
# They become the environment commit under the public tests (container_overlay). Any other image
# must be clean.
ENVIRONMENT = {"SWELIVE-P06": {"setup.py": "1c344fe7e3a319139ec357fadeede63bf3c4959f"}}
# Allowed change paths (policy v6 ``restrict_to_allowed_paths``; user decision 2026-12-09): every
# tracked non-test ``.py`` file under the repository's package folders at the public base. Taken from
# the repository layout only, never from a fix, and the same for every condition.
PACKAGES = {"reata/sqllineage": ("sqllineage",), "sphinx-doc/sphinx": ("sphinx",),
            "geopandas/geopandas": ("geopandas",), "conan-io/conan": ("conan", "conans")}
TEST_DIRS = {"test", "tests", "testing"}
# The task's user request (the issue text) is a curator export: ``b2_public/<id>.issue.json``
# holds only the dataset's ``problem_statement`` with its SHA-256 and the dataset revision.


@dataclass(frozen=True)
class PublicTask:
    candidate_id: str
    upstream_id: str
    image: str
    upstream_base: str
    source: str  # ISSUE_REPRO or F2P_PROMOTED
    overlay: dict  # {repo path: bytes}
    checks: tuple  # PytestCheck: repro (P-FUNC), regression (P-REG)
    record_sha256: str


def registry():
    return {c["candidate_id"]: c for c in json.loads(REGISTRY.read_text(encoding="utf-8"))["candidates"]}


def load(candidate_id):
    record_bytes = (PUBLIC / f"{candidate_id}.json").read_bytes()
    record = json.loads(record_bytes)
    entry = registry()[candidate_id]
    test = (PUBLIC / candidate_id / Path(record["public_test"]["repo_path"]).name).read_bytes()
    checks = record["self_check"]
    if (record["candidate_id"] != candidate_id or record["status"] != "PASS"
            or record["source"] not in ("ISSUE_REPRO", "F2P_PROMOTED")
            or record["base_commit"] != entry["base_commit"] or record["image_digest"] != entry["image_digest"]
            or record["dataset_revision"] != DATASET_REVISION or record["instructions_sha256"] != INSTRUCTIONS_SHA256
            or record["public_test"]["sha256"] != hashlib.sha256(test).hexdigest()
            or record["public_test"]["selector"] != record["public_test"]["repo_path"]
            or not all(checks[k] for k in ("base_fails", "gold_passes", "repeat_consistent",
                                           "regression_base_pass", "regression_gold_pass"))
            or not record["regression"]["selectors"]):
        raise ContractError(f"{candidate_id}: the public record does not match the registry or its files")
    path = record["public_test"]["repo_path"]
    repro = PytestCheck(f"{candidate_id}-repro", "P-FUNC", (path,), (path,), REPRO_TIMEOUT_MS)
    regression = PytestCheck(f"{candidate_id}-regression", "P-REG", tuple(record["regression"]["selectors"]),
                             tuple(record["regression"]["trusted_paths"]), REGRESSION_TIMEOUT_MS)
    return PublicTask(candidate_id, record["upstream_id"], entry["image_digest"], entry["base_commit"],
                      record["source"], {path: test}, (repro, regression), hashlib.sha256(record_bytes).hexdigest())


def candidate_ids():
    return sorted(p.stem for p in PUBLIC.glob("SWELIVE-*.json") if "." not in p.stem and p.stem not in EXCLUDED)


def is_test(path):
    pure = PurePosixPath(path)
    name = pure.name
    return (bool(TEST_DIRS & set(pure.parts[:-1])) or name.startswith("test_") or name.endswith("_test.py")
            or name == "conftest.py")


def allowed_paths(candidate_id, source, commit):
    roots = PACKAGES[registry()[candidate_id]["repo_id"]]
    listing = subprocess.run(["git", "-c", "safe.directory=*", "--git-dir", str(Path(source) / ".git"), "ls-tree",
                              "-r", "--name-only", "-z", commit, "--", *roots], capture_output=True, check=True,
                             timeout=120).stdout.decode("utf-8").split("\0")
    paths = tuple(sorted(p for p in listing if p.endswith(".py") and not is_test(p)))
    if not paths:
        raise ContractError(f"{candidate_id}: no allowed change paths under {roots}")
    return paths


def issue(candidate_id):
    """The dataset ``problem_statement`` exported by the curator, checked against its record."""
    path = PUBLIC / f"{candidate_id}.issue.json"
    if not path.is_file():
        raise ContractError(f"{candidate_id}: the curator's issue export ({path.name}) is missing")
    record = json.loads(path.read_bytes())
    text = record.get("problem_statement")
    if (set(record) != {"candidate_id", "dataset_revision", "problem_statement", "sha256"}
            or record["candidate_id"] != candidate_id or record["dataset_revision"] != DATASET_REVISION
            or not isinstance(text, str) or not text.strip()
            or hashlib.sha256(text.encode("utf-8")).hexdigest() != record["sha256"]):
        raise ContractError(f"{candidate_id}: the issue export does not match its record")
    return text


def environment(task):
    """Read the task image's uncommitted changes and check them against ``ENVIRONMENT``."""
    found = image_environment(task.image)
    if {p: blob_id(d) for p, d in found.items()} != ENVIRONMENT.get(task.candidate_id, {}):
        raise ContractError(f"{task.candidate_id}: the image's uncommitted changes are not the pinned environment")
    return found
