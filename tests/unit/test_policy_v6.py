"""DL-044: aah-policy-v6 is v5 with the track B public check parser; v5 bytes stay frozen."""

import json
from pathlib import Path

from aah.domain.policy_version import load_policy_version
from aah.runtime.container_checks import PARSER



def test_v6_differs_from_v5_only_in_identity_parser_and_decisions():
    v5, v5_hash = load_policy_version(Path("configs/policy/aah-policy-v5.json"))
    v6, v6_hash = load_policy_version(Path("configs/policy/aah-policy-v6.json"))
    assert v5_hash == "f9532d91c1669b8837d20b121ef94f524079b96adafacc887cdf500e991c0a09"
    assert v6_hash == "2af2105c12eff649677daaf9dc5f62baa938f14ddda5da35f49fba177e6d9f97"
    assert v6.version_id == "aah-policy-v6" and v6.public_check_parser == PARSER
    assert v6.decision_ids == (*v5.decision_ids, "DL-044")
    same = ("unittest_classes", "restrict_to_allowed_paths", "t2_min_duplicates", "completion_rule", "graph_rules")
    assert all(getattr(v6, name) == getattr(v5, name) for name in same)
    document = json.loads(Path("configs/policy/aah-policy-v6.json").read_bytes())
    assert document["schema_version"] == "1.3"
