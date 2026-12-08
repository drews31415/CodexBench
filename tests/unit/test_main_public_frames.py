"""Function-level Main public checks (X0-a): worker output, frame verification and fingerprints."""

from pathlib import Path
import subprocess
import sys
from time import monotonic

import pytest

from aah.domain import CheckStatus, ContractError
from benchmarks.main_public import public_frames as pf


BASE = Path("benchmarks/main_public/AAH-D04/base")
SUITE_PATHS = {"P-FUNC": "public_checks/test_functional.py", "P-REG": "public_checks/test_regression.py"}


def local(script, flags, request, deadline, **_):
    """The worker is plain Python; run it with this interpreter instead of the pinned Docker image."""
    return subprocess.run([sys.executable, *flags, "-c", script.decode()], input=request,
                          capture_output=True, timeout=max(1, deadline - monotonic()))


def modules(**overrides):
    found = {p.stem: p.read_bytes() for p in BASE.glob("*.py")}
    found.update({name: body.encode() for name, body in overrides.items()})
    return found


def suites():
    return {kind: (BASE / path).read_bytes() for kind, path in SUITE_PATHS.items()}


def run(mods, kind):
    outcome = pf.run_frames(mods, {kind: suites()[kind]}, {kind: SUITE_PATHS[kind]}, monotonic() + 30,
                            transport=local)[kind]
    executed = {name + ".py": body for name, body in mods.items()}
    executed[SUITE_PATHS[kind]] = suites()[kind]
    return outcome, executed


def test_base_reports_each_case_with_a_snapshot_frame():
    outcome, executed = run(modules(), "P-FUNC")
    (case,) = pf.case_results("AAH-D04-P-FUNC", outcome["cases"], executed, dict(executed))
    assert case.test_id == "public_checks/test_functional.py::Functional::test_restores_future_and_overdue_ticks"
    assert case.status == CheckStatus.FAIL and case.error_type == "AssertionError"
    assert dict(case.frame) == {"path": "public_checks/test_functional.py", "line": 8}
    assert "(18, 'b')" in case.message and case.fingerprint


def test_exception_in_submitted_module_is_located_in_that_module():
    broken = "def restore_queue(records, current_tick):\n    return sorted((r['due'], r['task_id']) for r in records)\n"
    outcome, executed = run(modules(restore=broken), "P-REG")
    (case,) = pf.case_results("AAH-D04-P-REG", outcome["cases"], executed, dict(executed))
    assert case.error_type == "KeyError" and dict(case.frame) == {"path": "restore.py", "line": 2}


def test_fixed_module_passes_without_failure_fields():
    fixed = ("from queue_order import ordered_queue\n\n\ndef restore_queue(records, current_tick):\n"
             "    return ordered_queue((r['due_tick'], r['task_id']) for r in records)\n")
    for kind in SUITE_PATHS:
        outcome, executed = run(modules(restore=fixed), kind)
        cases = pf.case_results(kind, outcome["cases"], executed, dict(executed))
        assert all(c.status == CheckStatus.PASS and c.fingerprint is None and c.frame is None for c in cases)


def test_syntax_error_is_a_load_failure_located_in_the_module():
    outcome, executed = run(modules(restore="def restore_queue(:\n"), "P-REG")
    assert outcome["load_error"] is True
    (case,) = pf.case_results("AAH-D04-P-REG", outcome["cases"], executed, dict(executed))
    assert case.test_id.endswith("::<module>") and case.error_type == "SyntaxError"
    assert dict(case.frame) == {"path": "restore.py", "line": 1}


def test_frame_is_dropped_when_the_snapshot_copy_differs_from_the_executed_bytes():
    outcome, executed = run(modules(), "P-FUNC")
    snapshot = {**executed, SUITE_PATHS["P-FUNC"]: b"# edited by the agent\n"}
    (case,) = pf.case_results("AAH-D04-P-FUNC", outcome["cases"], executed, snapshot)
    assert case.frame is None and case.fingerprint


def test_frame_line_must_fall_inside_the_file():
    assert pf.stable_frame([["restore.py", 99]], {"restore.py": b"x = 1\n"}, {"restore.py": b"x = 1\n"}) is None
    assert pf.stable_frame([["/usr/lib/python3/x.py", 1]], {}, {}) is None


def test_fingerprint_keeps_assertion_values_and_masks_addresses():
    assert pf.normalize_message("<obj at 0x7f3a2b1c>\r\n1 != 2  ") == "<obj at 0x?>\n1 != 2"
    one = pf.case_results("C", [{"test_id": "t", "status": "FAIL", "error_type": "AssertionError",
                                 "message": "1 != 2", "frames": []}], {}, {})[0]
    two = pf.case_results("C", [{"test_id": "t", "status": "FAIL", "error_type": "AssertionError",
                                 "message": "1 != 3", "frames": []}], {}, {})[0]
    assert one.fingerprint != two.fingerprint


def test_worker_reports_only_frames_inside_known_files():
    outcome, _ = run(modules(), "P-FUNC")
    assert all(path in {"public_checks/test_functional.py", "codec.py", "queue_order.py", "restore.py"}
               for case in outcome["cases"] for path, _ in case["frames"])


def test_malformed_or_empty_worker_output_is_rejected():
    def reply(stdout):
        return lambda *a, **k: subprocess.CompletedProcess([], 0, stdout, b"")
    for body in (b'{"P-FUNC": {"load_error": false, "cases": []}}',
                 b'{"P-FUNC": {"load_error": false, "cases": [{"test_id": "a", "status": "MAYBE"}]}}',
                 b'{"OTHER": {"load_error": false, "cases": []}}'):
        with pytest.raises(ContractError):
            pf.run_frames(modules(), {"P-FUNC": b""}, {"P-FUNC": "x.py"}, monotonic() + 5, transport=reply(body))


def test_counts_runner_and_its_worker_are_unchanged():
    from benchmarks.main_public import public_runner
    from evaluation import source_suites
    assert public_runner.PARSER == "main-unittest-counts-v1" and pf.PARSER != public_runner.PARSER
    assert pf.WORKER_SHA256 != source_suites.WORKER_SHA256


def test_subtest_failures_roll_up_into_the_parent_test():
    base = Path("benchmarks/main_public/AAH-C02/base")
    mods = {p.stem: p.read_bytes() for p in base.glob("*.py")}
    suite = (base / "public_checks/test_functional.py").read_bytes()
    outcome = pf.run_frames(mods, {"P-FUNC": suite}, {"P-FUNC": "public_checks/test_functional.py"},
                            monotonic() + 30, transport=local)["P-FUNC"]
    (case,) = outcome["cases"]
    assert case["status"] == "FAIL" and case["message"].startswith("(lines=")
