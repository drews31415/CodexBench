"""X1 independent judge for one frozen run (DL-038, DL-039): the X1 curator kit in its own process.

Same contract as ``evaluation.main_curator``'s CLI, with ``X1Kit`` (signature allowances,
Track A layout). Run by the X1 schedule as a subprocess; private suites never enter the
schedule's process, and only codes and hashes are printed.

  python -m evaluation.x1_judge --kit <kit> --manifest
  python -m evaluation.x1_judge --kit <kit> --request <request.json> --artifacts <dir> --results <dir>
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from aah.domain import ContractError, load_record
from aah.workspace.snapshot import read_regular
from evaluation.runner import EvaluationRequest, write_result
from evaluation.x1_curator import X1Kit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kit", type=Path, required=True, help="the X1 curator kit for one task")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--manifest", action="store_true", help="print the evaluator manifest hash only")
    mode.add_argument("--request", type=Path, help="EvaluationRequest JSON written by the X1 schedule")
    parser.add_argument("--artifacts", type=Path, help="the run's content-addressed artifact root")
    parser.add_argument("--results", type=Path, help="directory that receives <run_id>.json")
    args = parser.parse_args()
    try:
        kit = X1Kit(args.kit)
        if args.manifest:
            print("X1_CURATOR_MANIFEST", kit.task_id, kit.manifest_hash)
            return 0
        if args.artifacts is None or args.results is None:
            parser.error("--request needs --artifacts and --results")
        request = load_record(EvaluationRequest, read_regular(args.request)[0])
        verdict = kit.evaluate(request, args.artifacts)
        write_result(args.results, verdict)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        # Contract messages are fixed diagnostics; never echo private suite content.
        print("X1_CURATOR_BLOCKED", str(error) if isinstance(error, ContractError) else type(error).__name__,
              file=sys.stderr)
        return 2
    print("X1_CURATOR_VERDICT", verdict.run_id, verdict.status)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
