"""Per-task inputs a Main public task needs under a policy version (DL-032, DL-034).

A runner calls this once per task and passes the same checker and allowed paths to every
condition A–E of the experiment, so the policy version is a property of the experiment, not
of a condition.
"""

from aah.domain import ContractError, PolicyVersion

from benchmarks.main_public import public_frames, public_runner
from benchmarks.main_public.qualify import read_task


def policy_inputs(policy: PolicyVersion, task_id: str, *, identity: dict | None = None, transport=None):
    """Return ``(check, allowed_paths)`` for ``orchestrator.run*(policy_version=policy, ...)``."""
    if policy.public_check_parser is None:
        check = public_runner.public_runner(task_id, identity=identity, transport=transport)
    elif policy.public_check_parser == public_frames.PARSER:
        check = public_frames.frames_runner(task_id, identity=identity, transport=transport)
    else:
        raise ContractError(f"no Main public checker produces {policy.public_check_parser}")
    allowed = tuple(read_task(task_id)[1].allowed_change_paths) if policy.restrict_to_allowed_paths else ()
    return check, allowed
