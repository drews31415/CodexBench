"""Track B Dev run (DL-044): one condition A or E slot on one track B task (default SWELIVE-P01) through the container path.

    python -m benchmarks.track_b.dev_live preflight --codex-linux <path> [--condition E]
    python -m benchmarks.track_b.dev_live execute   --codex-linux <path> [--condition E] --plan <plan sha256>

``preflight`` makes no model call: the same slot, checks and orchestrator run against a fake model
API on a private Docker network, without credentials. It prints the plan hash. ``execute`` is the
real Codex call with the ChatGPT login (``auth.json`` only, copied into a per-run home in the client
container); it refuses to start unless ``--plan`` names the plan of a recorded ``MODEL_FREE_VERIFIED``
preflight. Outputs go to ``results/track-b-dev/`` (Git-excluded). Independent evaluation is not
done here: the frozen patch goes to the curator, who holds the private tests.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from uuid import uuid4

from aah.domain import (Condition, ContractError, FixedRequirements, RepositoryRef, RunRequest, canonical_json_bytes,
                        load_policy_version, resolve_condition, sha256_bytes)
from aah.reporting.store import RunStore
from aah.runtime.container_checks import container_checks
from aah.runtime.container_exec import ContainerPlan
from aah.runtime.container_overlay import host_overlay
from aah.runtime.container_slot import export_source, run_container_slot
from aah.workflow.budget import Limits
from aah.workflow.orchestrator import run_prepared_experiment
from aah.workspace.patch import store_bytes
from aah.workspace.snapshot import read_base
from benchmarks.main_public.main_schedule import REVIEW_STOPS, MainRuntime
from benchmarks.smoke import live_dev01, s4
from benchmarks.track_b import public

ROOT = public.ROOT
TASK = "SWELIVE-P01"


def _limits(a_wall_ms):
    """condition -> (limits, recovery cap); B–E follow the pilot recovery cap of 2 (AGENTS.md §5.5)."""
    return {c: ((Limits(a_wall_ms, 1, 0, 100, 15_000), 0) if c == "A" else (Limits(1_800_000, 3, 2, 100, 15_000), 2))
            for c in "ABCDE"}


# experiment -> (experiment ID, results directory, condition limits). Main (DL-045): every condition
# has the same 30-minute wall budget and one initial turn; Dev keeps A at 15 minutes.
EXPERIMENTS = {"dev": ("aah-track-b-dev-v1", ROOT / "results" / "track-b-dev", _limits(900_000)),
               "main": ("aah-track-b-main-v1", ROOT / "results" / "track-b-main", _limits(1_800_000))}
CONDITIONS = EXPERIMENTS["dev"][2]
POLICY = ROOT / "configs/policy/aah-policy-v6.json"
POLICY_SHA256 = "2af2105c12eff649677daaf9dc5f62baa938f14ddda5da35f49fba177e6d9f97"
CLIENT_IMAGE = "python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
# @openai/codex 0.166.0 linux-x64 (npm tarball cbc00a26…, integrity verified), vendor musl binary.
CODEX_LINUX_SHA256 = "b8a11fedf24b2dfb59a70c9e52b030f9a508dcd49cd2dd0d41956f4c785156b8"
# Same package, bin/codex-code-mode-host: must sit next to --codex-linux (first execute ran without it).
CODE_MODE_HOST_SHA256 = "657f4e902726e05867c937b583049d5997e057f8cd0ab40450633c9c9ef8d630"
# Same package, codex-path/rg: must sit next to --codex-linux as ``rg`` (the second execute had no rg).
RIPGREP_SHA256 = "e62198eb19b136b88c330af83647b5a962cb99b6b1f066758568f12de1974849"
# ChatGPT login candidates; the first execute's egress record confirms or corrects them.
EGRESS = ("chatgpt.com:443", "auth.openai.com:443")
TURN_SECONDS = 600
SUPPLEMENT_CAP = 2048
# The user request is the issue text exactly as the dataset gives it, after one fixed line.
REQUEST = "Resolve the following issue in this repository.\n\n{issue}"
DISABLED = ("apps", "plugins", "hooks", "shell_snapshot", "browser_use", "computer_use", "image_generation",
            "multi_agent", "multi_agent_v2", "daemon_auto_start", "auth_elicitation")
FAKE_MODEL_WARNING = "Model metadata for `fake-model` not found"  # the fake API only
FAKE_SCRIPT = "echo '# aah track B preflight' >> /testbed/README.md; echo done"


def live_config():
    """Codex settings after ``exec``; the track A choices without the Windows sandbox entries."""
    overrides = ('approval_policy="never"', "project_doc_max_bytes=0", "allow_login_shell=false",
                 'model_provider="openai"', f'model_reasoning_effort="{live_dev01.EFFORT}"')
    return ("--model", live_dev01.MODEL, *(a for o in overrides for a in ("-c", o)),
            *(a for f in DISABLED for a in ("--disable", f)))


def fake_config(api):
    provider = (f'model_providers.fake={{name="fake",base_url="http://{api}:8080/v1",'
                'wire_api="responses",requires_openai_auth=false}')
    return ("-c", 'model_provider="fake"', "-c", 'model="fake-model"', "-c", provider,
            "-c", 'approval_policy="never"')


def code_mode_host(codex_linux, name="codex-code-mode-host"):
    path = Path(codex_linux).with_name(name)
    if not path.is_file():
        raise ContractError(f"{path} is missing")
    return path


def agent_errors(store_root):
    """``error`` items Codex reported during the turn (e.g. a tool host that failed to start)."""
    found = []
    for path in sorted(Path(store_root, "restricted").glob("*.json")):
        try:
            event = json.loads(path.read_bytes())
        except ValueError:
            continue
        item = event.get("item") if isinstance(event, dict) else None
        if event.get("type") == "error" or (isinstance(item, dict) and item.get("type") == "error"):
            found.append(str((item or event).get("message", ""))[:200])
    return found


def remove_tree(path):
    """Delete a work folder, read-only git files included; False (recorded) when it cannot.

    DL-045: ``rmtree(ignore_errors=True)`` failed silently on read-only git objects on Windows and
    left 166 folders (2.2 GB) during track B Main."""
    def writable(function, target, _):
        os.chmod(target, stat.S_IWRITE)
        function(target)
    try:
        shutil.rmtree(path, onexc=writable)
    except OSError:
        return False
    return not Path(path).exists()


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def plan_record(codex_linux, condition, task_id=TASK, experiment="dev"):
    experiment_id, _, conditions = EXPERIMENTS[experiment]
    limits, recovery_cap = conditions[condition]
    """Everything the run depends on; its hash is what the user approves."""
    task = public.load(task_id)
    policy, policy_hash = load_policy_version(POLICY)
    if policy_hash != POLICY_SHA256 or policy.public_check_parser != "swe-live-pytest-junit-v1":
        raise ContractError("policy v6 differs from the issued file")
    if sha256_file(codex_linux) != CODEX_LINUX_SHA256:
        raise ContractError("the Linux Codex binary differs from the verified 0.166.0 build")
    if sha256_file(code_mode_host(codex_linux)) != CODE_MODE_HOST_SHA256:
        raise ContractError("codex-code-mode-host next to the Linux Codex binary differs from the 0.166.0 build")
    if sha256_file(code_mode_host(codex_linux, "rg")) != RIPGREP_SHA256:
        raise ContractError("rg next to the Linux Codex binary differs from the 0.166.0 package")
    issue = public.issue(task_id)
    request_text = REQUEST.format(issue=issue)
    code = {p.relative_to(ROOT).as_posix(): sha256_bytes(p.read_bytes().replace(b"\r\n", b"\n"))
            for base in ("src/aah", "benchmarks/track_b", "benchmarks/smoke", "benchmarks/main_public")
            for p in sorted((ROOT / base).rglob("*.py"))}
    return {"schema_version": "1.0", "experiment_id": experiment_id, "task": task_id, "condition": condition,
            "recovery_cap": recovery_cap,
            "task_image": task.image, "client_image": CLIENT_IMAGE, "codex_linux_sha256": CODEX_LINUX_SHA256,
            "code_mode_host_sha256": CODE_MODE_HOST_SHA256, "ripgrep_sha256": RIPGREP_SHA256,
            "public_record_sha256": task.record_sha256, "policy": {"path": "configs/policy/aah-policy-v6.json",
                                                                   "sha256": policy_hash},
            "model": live_dev01.MODEL, "reasoning_effort": live_dev01.EFFORT, "codex_config": list(live_config()),
            "egress_allow": list(EGRESS), "request_sha256": sha256_bytes(request_text.encode("utf-8")),
            "limits": {"wall_ms": limits.wall_ms, "max_turns": limits.max_turns, "max_recoveries": limits.max_recoveries,
                       "max_transitions": limits.max_transitions, "cleanup_reserve_ms": limits.cleanup_reserve_ms},
            "turn_seconds": TURN_SECONDS, "supplement_cap": SUPPLEMENT_CAP,
            "code_sha256": sha256_bytes(canonical_json_bytes(code))}, request_text


def run(mode, codex_linux, condition="A", plan_hash=None, credentials=None, task_id=TASK, experiment="dev",
        reraise=True):
    plan, request_text = plan_record(codex_linux, condition, task_id, experiment)
    EXPERIMENT_ID, RESULTS, conditions = EXPERIMENTS[experiment]
    limits, recovery_cap = conditions[condition]
    digest = sha256_bytes(canonical_json_bytes(plan))
    if mode == "execute":
        if plan_hash != digest:
            raise ContractError(f"--plan does not name the current plan ({digest})")
        verified = [p for p in RESULTS.glob("preflight-*/operator.json")
                    if json.loads(p.read_bytes()).get("status") == "MODEL_FREE_VERIFIED"
                    and json.loads(p.read_bytes()).get("plan_sha256") == digest]
        if not verified:
            raise ContractError("no MODEL_FREE_VERIFIED preflight for this plan")
        auth = Path(credentials)
        if not auth.is_file() or auth.name != "auth.json":
            raise ContractError("execute needs the Codex auth.json of the ChatGPT login")
    task = public.load(task_id)
    run_id = str(uuid4())
    out = RESULTS / f"{mode}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{run_id[:8]}"
    store = RunStore(out / run_id, run_id)
    operator = {"schema_version": "1.0", "mode": mode, "run_id": run_id, "output_dir": out.relative_to(ROOT).as_posix(), "plan": plan, "plan_sha256": digest,
                "launch_attempts": 0, "status": "BLOCKED",
                "started_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    work = Path(tempfile.mkdtemp(prefix="aah-trackb-dev-"))
    outside = None
    try:
        source = work / "source"
        upstream = export_source(task.image, source)
        found = public.environment(task)
        environment, commit = host_overlay(source, upstream, task.overlay, found)
        allowed = public.allowed_paths(task_id, source, commit)
        operator.update(upstream_commit=upstream, public_commit=commit, allowed_paths=len(allowed))
        policy, _ = load_policy_version(POLICY)
        fixed = FixedRequirements(task_id, request_text, sha256_bytes(request_text.encode("utf-8")), "track-b-container",
                                  tuple(c.check_id for c in task.checks))
        request = RunRequest(run_id, task_id, EXPERIMENT_ID, RepositoryRef(task_id.lower(), source, commit), fixed,
                             resolve_condition(Condition(condition)), digest, "research")
        check, evidence = container_checks(task.image, read_base(source, commit), task.checks,
                                           repo_id=task_id.lower(), base_commit=commit,
                                           image_base=read_base(source, environment))
        operator["check_environment_hash"] = evidence["environment_hash"]
        name = f"d{run_id.replace('-', '')[:10]}"
        if mode == "preflight":
            outside = FakeOutside(name)
            outside.start()
            plan_ = ContainerPlan(name, task.image, CLIENT_IMAGE, Path(codex_linux),
                                  egress_allow=(f"{outside.api}:8080",), egress_network=outside.network,
                                  code_mode_host=code_mode_host(codex_linux),
                                  ripgrep=code_mode_host(codex_linux, "rg"))
            config, credentials_ = fake_config(outside.api), ()
        else:
            plan_ = ContainerPlan(name, task.image, CLIENT_IMAGE, Path(codex_linux), egress_allow=EGRESS,
                                  code_mode_host=code_mode_host(codex_linux),
                                  ripgrep=code_mode_host(codex_linux, "rg"))
            config, credentials_ = live_config(), (Path(credentials),)

        def experiment(manager, handle, dispatch, unchanged):
            runtime = MainRuntime(request, handle, store.root, s4.LIVE_CONFIG, dispatch, live_dev01._event_summary,
                                  live_dev01.EVENT_TYPES, unchanged, experiment_id=EXPERIMENT_ID, recovery_cap=recovery_cap,
                                  task_ids=frozenset({task_id}))
            print("TRACK_B_DEV_START", mode, task_id, condition, flush=True)
            result = run_prepared_experiment(request, runtime=runtime, config=s4.LIVE_CONFIG, manager=manager,
                                             handle=handle, store=store, limits=limits, check=check,
                                             supplement_cap=SUPPLEMENT_CAP, baseline_checks=True,
                                             policy_version=policy, allowed_paths=allowed)
            operator.update(stop_reason=result.stop_reason, public_check_status=result.public_check_status,
                            artifact_status=result.artifact_status, turns_used=result.turns_used,
                            recoveries_reserved=result.recoveries_reserved,
                            frozen_patch=None if result.frozen_patch is None else result.frozen_patch.patch_hash)

        run_container_slot(request, plan=plan_, credentials=credentials_, work_root=work / "work",
                           artifact_root=store.root / "artifacts", operator=operator, experiment=experiment,
                           config=config, turn_seconds=TURN_SECONDS, overlay=(upstream, task.overlay, found))
        operator["agent_errors"] = [m for m in agent_errors(store.root)
                                    if not (mode == "preflight" and m.startswith(FAKE_MODEL_WARNING))]
        clean = (not operator["agent_errors"] and operator.get("container_cleanup_confirmed") and operator.get("workspace_cleaned")
                 and not operator.get("credential_leak") and operator.get("artifact_status") == "complete")
        if mode == "preflight":
            ok = (clean and operator["launch_attempts"] == operator.get("turns_used", -1) >= 1
                  and operator.get("stop_reason") not in REVIEW_STOPS)
            operator["status"] = "MODEL_FREE_VERIFIED" if ok else "PREFLIGHT_FAILED"
        else:
            operator["status"] = ("LIVE_RUN_RECORDED" if clean and operator["launch_attempts"] == operator.get("turns_used")
                                  and operator.get("stop_reason") not in REVIEW_STOPS else "REVIEW_REQUIRED")
    except Exception as error:
        operator["error"] = f"{type(error).__name__}: {error}"
        if reraise:
            raise
    finally:
        if outside is not None:
            outside.stop()
        operator["temp_cleaned"] = remove_tree(work)
        operator["finished_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        out.mkdir(parents=True, exist_ok=True)
        store_bytes(out, "operator.json", canonical_json_bytes(operator))
        print("TRACK_B_DEV", operator["status"], digest, out / "operator.json", flush=True)
    return operator


class FakeOutside:
    """Preflight only: a fake Responses API on its own Docker network (tests/fixtures/runtime)."""

    def __init__(self, name):
        self.network, self.api = f"aah-{name}-ext", f"aah-{name}-api"

    def start(self):
        fixture = ROOT / "tests/fixtures/runtime"
        subprocess.run(["docker", "network", "create", self.network], capture_output=True, check=True)
        subprocess.run(["docker", "run", "-d", "--rm", "--name", self.api, "--network", self.network,
                        "-e", f"FAKE_SCRIPT={FAKE_SCRIPT}", "-v", f"{fixture}:/aah-fixture:ro", CLIENT_IMAGE,
                        "python", "/aah-fixture/fake_responses.py", "8080"], capture_output=True, check=True)

    def stop(self):
        subprocess.run(["docker", "rm", "-f", self.api], capture_output=True)
        subprocess.run(["docker", "network", "rm", self.network], capture_output=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("plan", "preflight", "execute"))
    parser.add_argument("--codex-linux", type=Path, required=True)
    parser.add_argument("--condition", choices=sorted(CONDITIONS), default="A")
    parser.add_argument("--task", choices=public.candidate_ids(), default=TASK)
    parser.add_argument("--experiment", choices=sorted(EXPERIMENTS), default="dev",
                        help="main runs go through benchmarks.track_b.main, which checks the freeze")
    parser.add_argument("--plan", help="execute: the plan SHA-256 printed by preflight")
    parser.add_argument("--auth", type=Path, default=Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json")
    args = parser.parse_args(argv)
    if args.mode == "plan":
        plan, _ = plan_record(args.codex_linux, args.condition, args.task, args.experiment)
        print(json.dumps(plan, indent=2))
        print("PLAN_SHA256", sha256_bytes(canonical_json_bytes(plan)))
        return 0
    if args.experiment == "main" and args.mode == "execute":
        parser.error("Main slots run only through benchmarks.track_b.main execute")
    operator = run(args.mode, args.codex_linux, args.condition, args.plan, args.auth if args.mode == "execute" else None,
                   args.task, args.experiment)
    return 0 if operator["status"] in ("MODEL_FREE_VERIFIED", "LIVE_RUN_RECORDED") else 1


if __name__ == "__main__":
    sys.exit(main())
