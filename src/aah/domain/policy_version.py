"""Versioned harness policy bundles applied identically to every condition of one experiment.

``POLICY_V1`` is the frozen behaviour of Main v1/v2 and the default everywhere. A later bundle is
loaded only from a versioned config file (e.g. ``configs/policy/aah-policy-v2.json``, DL-032–034)
and changes only what its fields name; the condition resolver and its graph/DCC isolation stay as
they are.
"""

from dataclasses import dataclass
import json
from pathlib import Path

from .wire import ContractError, Identifier, WireRecord, canonical_json_bytes, load_record, sha256_bytes


# Fields added after schema 1.0. A 1.0 file predates them and reads them as null (the v1 rule);
# from 1.1 on they are required like every other field.
_ADDED_IN_1_1 = ("t2_min_duplicates",)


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

    def validate(self) -> None:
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
    if isinstance(document, dict) and document.get("schema_version") == "1.0":
        if any(name in document for name in _ADDED_IN_1_1):
            raise ContractError("schema 1.0 policy file names a field added in 1.1")
        record = canonical_json_bytes({**document, **{name: None for name in _ADDED_IN_1_1}})
    return load_record(PolicyVersion, record), sha256_bytes(data)
