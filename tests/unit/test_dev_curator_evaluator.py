import json
from subprocess import CompletedProcess

import pytest

from aah.domain import CheckStatus, canonical_json_bytes, sha256_bytes
from benchmarks.followup.dev_curator_evaluator import INTERFACES, interface_preserved, observe, read_suite
from benchmarks.followup.dev_curator_preflight import public_suite


def test_curator_sends_inputs_without_expected_outcomes():
    cases = public_suite("DEV-07")["functional"]
    modules = ["preview_policy.py", "preview.py"]
    sources = dict.fromkeys(modules, "public module")
    definition = {"modules": modules, "entry": "preview_enabled"}

    def observe_input(worker, flags, payload, deadline):
        assert json.loads(payload) == {
            "entry": "preview_enabled", "modules": modules, "sources": sources,
            "inputs": [case["args"] for case in cases],
        }
        # A matching return value cannot mask a mutation of submitted arguments.
        results = [
            {"value": True, "error_type": None, "input_unchanged": True},
            {"value": True, "error_type": None, "input_unchanged": False},
        ]
        return CompletedProcess([], 0, canonical_json_bytes(results), b"")

    assert observe(sources, definition, cases, observe_input) == CheckStatus.FAIL


def test_curator_suite_digest_is_checked_before_parsing(tmp_path):
    suite = public_suite("DEV-08")
    raw = canonical_json_bytes(suite)
    path = tmp_path / "public-suite.json"
    path.write_bytes(raw)
    digest = sha256_bytes(raw)
    assert read_suite("DEV-08", path, digest) == suite
    path.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="hash or size mismatch"):
        read_suite("DEV-08", path, digest)


def test_curator_signature_preserves_keyword_arguments():
    name, parameters = INTERFACES["DEV-08"]
    assert interface_preserved("def load_layout(document): return document", name, parameters)
    assert not interface_preserved("def load_layout(document, /): return document", name, parameters)
    assert not interface_preserved("def load_layout(document=None): return document", name, parameters)
