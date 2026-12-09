"""Versioned harness policy bundles applied identically to every condition of one experiment.

``POLICY_V1`` is the frozen behaviour of Main v1/v2 and the default everywhere. A later bundle is
loaded only from a versioned config file (e.g. ``configs/policy/aah-policy-v2.json``, DL-032–034)
and changes only what its fields name; the condition resolver and its graph/DCC isolation stay as
they are.
"""

from dataclasses import dataclass, field
import json
from pathlib import Path

from .wire import ContractError, Identifier, WireRecord, canonical_json_bytes, load_record, sha256_bytes


# Fields added after schema 1.0, by the minor version that added them. A file of an earlier minor
# version predates them and reads them as null (the v1 rule); from that version on they are
# required like every other field.
_ADDED = {1: ("t2_min_duplicates",), 2: ("completion_rule",), 3: ("graph_rules",)}

# Completion observation (DL-040). ``None`` records a completion only from an explicit
# ``completion.declared`` runtime event; ``exec_turn_end`` also treats a normal end of a Codex CLI
# exec turn that produced a final agent message as an implicit completion declaration.
COMPLETION_RULES = ("exec_turn_end",)

# Graph strategy rules (DL-043). ``None`` keeps the file-level v2 rules. ``symbol-v1``: a best-score
# tie across at most ``TIE_FILES`` files targets all of them, an alternative is excluded only when
# its symbol overlaps a current change hunk, and a T4 failure localized (failure frame or public
# test dependency) to an unchanged function or class may relocalize to it.
GRAPH_RULES = ("symbol-v1",)


@dataclass(frozen=True)
class PolicyVersion(WireRecord):
    version_id: Identifier
    # Every B–E public check must come from this parser; ``None`` leaves the runner's checker as is.
    public_check_parser: Identifier | None
    # Repository graph: also treat ``test_*`` methods of direct ``TestCase`` subclasses as tests.
    unittest_classes: bool
    # Graph strategy targets only the task's public modifiable paths; cross-file ties fall back.
    restrict_to_allowed_paths: bool
    decision_ids: tuple[Identifier, ...]
    # T2 (DL-036): stagnation needs at least this many duplicates among the recent searches.
    # ``None`` keeps the v1 ratio rule (duplicates / window >= 0.67).
    t2_min_duplicates: int | None = None
    # Left out of the canonical bytes while unset so that v1–v3 records keep their hashes.
    completion_rule: Identifier | None = field(default=None, metadata={"omit_if_none": True})
    graph_rules: Identifier | None = field(default=None, metadata={"omit_if_none": True})

    def validate(self) -> None:
        if self.completion_rule is not None and self.completion_rule not in COMPLETION_RULES:
            raise ContractError("unknown completion rule")
        if self.graph_rules is not None and (self.graph_rules not in GRAPH_RULES or not self.restrict_to_allowed_paths):
            raise ContractError("graph rules need a known value and allowed-path restriction")
        if self.t2_min_duplicates is not None and self.t2_min_duplicates < 1:
            raise ContractError("t2_min_duplicates must be positive")
        if len(set(self.decision_ids)) != len(self.decision_ids):
            raise ContractError("duplicate decision ID")
        if self.version_id != POLICY_V1_ID and not self.decision_ids:
            raise ContractError("a policy version other than v1 needs its approval decisions")

    @property
    def is_v1(self) -> bool:
        return self == POLICY_V1


POLICY_V1_ID = "aah-policy-v1"
POLICY_V1 = PolicyVersion(POLICY_V1_ID, None, False, False, ())


def load_policy_version(path: Path) -> tuple[PolicyVersion, str]:
    """Return the bundle and the SHA-256 of the exact file bytes it was read from."""
    data = Path(path).read_bytes()
    record = data
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        document = None
    version = document.get("schema_version") if isinstance(document, dict) else None
    minor = int(version[2:]) if isinstance(version, str) and version[:2] == "1." and version[2:].isdigit() else None
    if minor is not None:
        later = tuple(name for added, names in _ADDED.items() if added > minor for name in names)
        if any(name in document for name in later):
            raise ContractError(f"schema {version} policy file names a field added later")
        if later:
            record = canonical_json_bytes({**document, **{name: None for name in later}})
    return load_record(PolicyVersion, record), sha256_bytes(data)
