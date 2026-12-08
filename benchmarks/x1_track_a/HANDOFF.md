# X1 track A Dev tasks: public side handoff

Status of this folder (2026-12-08). This note covers public material only.
No private suite, hidden test, curator output or model call was written, read or made while building it ([DL-039](../../docs/project/DECISION_LOG.md): X1, conditions A/B, `gpt-6-luna` low, `aah-policy-v3`; [DL-038](../../docs/project/DECISION_LOG.md): Main-style Docker curator kits, X0-c = two batch runs compared).

## What exists

- **Repos.** 6 pure-Python repos in `repos/`: `X1-AUTH`, `X1-ORDER`, `X1-INGEST`, `X1-SCHED`, `X1-INDEX`, `X1-CONF`.
  - Each has 12 to 15 modules and 1,001 to 1,011 module lines.
- **Task packages.** 24 packages, `X1A-<REPO>-0N/`. Each holds:
  - `task.json`, which loads as `preflight.X1Task`: the Main `PublicTask` fields plus `allowed_signature_changes`.
  - `base/`: the baseline and `public_checks/` in unittest form, read by `main-unittest-frames-v1`.
  - `build.py` regenerates every `base/` from `repos/`.
- **Variants.** `variants/<task>.py` holds 2 alternatives and 3 partial fixes per task (BQ05), as edit lists against `base/`.
  - This is author material. The curator must not open it.
- **`preflight.py`.** A model-free preflight; the module docstring lists its checks. Its report has the AMD-01 objective shape:
  - profile `x1-objective-dev-v1`;
  - per task, `variants.<name>.{kind, public_pass, instruction, ...}` and `checks` with BQ07/09/10/12/13;
  - `variants_manifest_sha256`, and `docker` (the image identity) when run with `--docker`.
- **`evaluation/x1_curator.py`.** It has five modes:
  - `pack`: builds the kits;
  - `evaluate`: the batch judging, in the `amd01_curator.evaluate_kit` shape, profile `x1-curator-v1`;
  - `hashes`: the AMD-02 revision snapshot;
  - `suites`: summarizes `x1-suites/`;
  - `reviews`: summarizes `x1-reviews/`.

  It reuses `amd01_curator._short`/`kit_hashes` and subclasses `main_curator.CuratorKit`. `amd01_curator.py` is unchanged.
- **Tests.**
  - `tests/unit/test_x1_track_a_preflight.py`: 29 tests.
  - `tests/unit/test_x1_curator.py`: 9 tests, run on a synthetic task.

## Signature rule (DL decision requested by the operator session)

The X1 judge keeps the Main rule: every existing top-level public function keeps its exact signature. New functions are allowed. The one exception is an explicit per-task list in `task.json`:

- the format is `"<module>.<function>:<parameter>"`;
- the listed parameter is appended with a default and nothing else changes;
- both `preflight.signature_problems` and `x1_curator.X1Kit.judge` read the list.

| Task | Choice | What changed |
| --- | --- | --- |
| X1A-CONF-03 | **Spec tightened; no allowance.** The closure over `Config.refs` needs no new parameter. | The mandatory text now says: keep names and signatures, with no exception. The three variants that had added `refs=` to `redact.secret_paths` were rewritten from the public spec to use a new helper, `redact.derived_secrets(found, refs)`; `secret_paths` is unchanged. |
| X1A-INGEST-01 | **Allowance.** The spec requires `logical_lines(text, delimiter=',')`, because quote detection depends on the delimiter. | `allowed_signature_changes: ["textutil.logical_lines:delimiter"]`. The mandatory text now names that single exception. |
| the other 22 | `allowed_signature_changes: []` | X1A-INGEST-03's optional `Report(columns=...)` is a class constructor. The Main rule, like `_interface`, covers only top-level functions, so it needs no entry. |

All 120 variants keep the rule: 0 instruction failures in the Docker report.

## Verification

| Command | Result |
| --- | --- |
| `python -m benchmarks.x1_track_a.preflight --docker --output <scratch>/x1-dev-report-docker.json` | **PASS 24/24**, `docker-pinned-image` (engine 29.9.3, `python@sha256:191083cd...`), `model_calls` 0, report sha256 `4042b8df0f064bfb59dfc17fd063d974d3d49323ad5f6bc5d5a425dbe308064c`, variants manifest `a1744ce9c1fae9a9343f40fcf98a22699683946e5f0a56b462f62eb3fd07fd5a` |
| `pytest tests/unit tests/contract` | 137 passed |
| `x1_curator.pack` on the 24 real tasks (scratch smoke run, instruction files taken from the main checkout) | 24 kits; each `baseline/` revision equals `base/` |

Partials that pass the public checks: 1/3 on 21 tasks, 0/3 on X1A-CONF-04, X1A-INDEX-01 and X1A-SCHED-03.
- A partial that passes public is the BQ05 shape the gate wants: the public checks are incomplete on purpose.
- The curator judging decides BQ05 for each task.

Reports live in the authoring session's scratchpad, not in Git (`results/` policy). Regenerate them with step 1 below; don't trust the copies.

## Operator commands, in order

Run them in PowerShell from any folder, with Docker Desktop on.

- `$kits` must be outside codexbench.
- `$out` is the records folder (results/, access-restricted).

```powershell
$repo = 'C:\Users\dldls\OneDrive\Code\codexbench'
$env:PYTHONPATH = "$repo\src;$repo"
$kits = 'C:\x1-kits'
$out  = "$repo\results\x1"
```

1. Development-side objective report (pinned image):

   ```powershell
   python -m benchmarks.x1_track_a.preflight --docker --output "$out\x1-dev-report.json"
   ```

   The last line must be `X1_PREFLIGHT PASS 24/24 docker-pinned-image`.

2. Pack the kits. The default reference is the first alternative. Override one with `--reference TASK=VARIANT`.

   ```powershell
   python -m evaluation.x1_curator pack --output $kits
   ```

   This prints both instruction hashes: give `suite_instructions_sha256` to the curator and `review_instructions_sha256` to the reviewer.

3. **Curator session.** A new session from a non-OpenAI provider works in `$kits` only, following `x1-curator-suite-instructions.md`. It writes:
   - `<task>/curator_tests/test_functional.py` and `test_regression.py`;
   - `x1-suites/<task>.json`.

   It must not open `x1-variants/`.

4. Check the curator records:

   ```powershell
   python -m evaluation.x1_curator suites --kits $kits --output "$out\x1-suites-summary.json"
   ```

5. Batch judging, twice, on the same kits (DL-038 X0-c):

   ```powershell
   python -m evaluation.x1_curator evaluate --kits $kits --dev-report "$out\x1-dev-report.json" --output "$out\x1-curator-run-1.json"
   ```

   ```powershell
   python -m evaluation.x1_curator evaluate --kits $kits --dev-report "$out\x1-dev-report.json" --output "$out\x1-curator-run-2.json"
   ```

6. Acceptance test:

   ```powershell
   python -m evaluation.x1_gate accept --runs "$out\x1-curator-run-1.json" "$out\x1-curator-run-2.json" --output "$out\x0c-acceptance.json"
   ```

7. Inclusion gate:

   ```powershell
   python -m evaluation.x1_gate gate --dev-report "$out\x1-dev-report.json" --curator-report "$out\x1-curator-run-1.json" --output "$out\x1-gate.json"
   ```

8. Only if the gate says `REVISE` for some tasks (AMD-02 §3, one round):
   1. Snapshot the kits:

      ```powershell
      python -m evaluation.x1_curator hashes --kits $kits --output "$out\x1-before-revise.json"
      ```

   2. A **new** revise session receives only the failing task IDs. It edits `curator_tests/` and rewrites `x1-suites/<task>.json` with round `REVISE`.
   3. Re-judge:

      ```powershell
      python -m evaluation.x1_curator evaluate --kits $kits --dev-report "$out\x1-dev-report.json" --before "$out\x1-before-revise.json" --output "$out\x1-curator-run-3.json"
      ```

   4. Run the gate again, with `--revisions` (a JSON object mapping each task ID to 1).
9. **Reviewer session.** A new session, separate from the curator's, preferably from another model family. It reviews only the `AWAIT_REVIEW` tasks, following `x1-review-instructions.md`, and writes `x1-reviews/<task>.json`. `evaluate` leaves the judging report it reads at `$kits\x1-curator-report.json`. Then:

   ```powershell
   python -m evaluation.x1_curator reviews --kits $kits --output "$out\x1-review-summary.json"
   ```

10. Manifest freeze. Record per task:
    - `public_spec_sha256`, `base_files_sha256` and `condition_inputs_sha256` from the step 1 report;
    - `curator_manifest_sha256` and `suite_sha256` from the final curator run;
    - the variants manifest hash.

    Any later edit means a new version (AGENTS.md §7).

## Still open

- **Uncommitted dependencies.** These must land in the merged checkout before step 1. They exist only uncommitted in the main checkout and were deliberately left out of this branch:
  - `benchmarks/main_public/public_frames.py`, `evaluation/amd02_gate.py`, `evaluation/x1_gate.py`, `configs/policy/aah-policy-v3.json`;
  - both `docs/project/X1_*_INSTRUCTIONS.md`.

  Without the instruction files, `pack` stops with `X1_CURATOR_BLOCKED`.
- **Live BQ09/BQ10.** The preflight checks access statically. The live MXC sandbox probe (the agent can't read `variants/`, kits or references) has not been run.
- **Runner wiring.** `benchmarks/main_public/public_runner.py`/`qualify.py` only know Main IDs, and Main code loads `task.json` as `PublicTask`. X1 runner code must load it with `preflight.X1Task` and pass `.public_task()` on.
- **BQ14 review focus:**
  - SCHED-02: deferral merge and `deferred_from`;
  - SCHED-04: same-slot dependency and the Kahn tie-break;
  - CONF-02: `$${` escape and the cycle message;
  - INGEST-03: issue order;
  - CONF-01 vs the Main family `preview-policy-layer-precedence`: both involve layered precedence, and BQ12 compares only family IDs.
- **Independence.** The authoring session wrote the tasks and all the variants. AMD-02 may want a non-author to re-derive at least one alternative per task before the freeze.

## Independent alternatives for gate v2 (public-only session, 2026-12-08)

Gate v2 no longer counts the reference alternative, so each task needed one more independent
alternative. A separate Claude Code session wrote them. It saw public material only: each
task's `task.json`, the public base repo and its public checks, plus the loader code in
`preflight.py` and `build.py`. It did not open the existing `variants/*.py` entries, any kit,
`curator_tests`, the per-task notes in this file, or anything under `results/`.

- Placement: each `variants/X1A-*.py` file got a block appended at its end
  (`_PUBLIC_ONLY_SESSION_VARIANTS`, then `VARIANTS = [*VARIANTS, *_PUBLIC_ONLY_SESSION_VARIANTS]`).
  The block was appended without reading the file. The loader is unchanged, and so is the
  reference (`alternatives[0]`).
- 24 alternatives, one per task, all named `alt-independent-*`. Each uses its own approach,
  edits allowed paths only, keeps public signatures (only the listed INGEST-01 allowance), and
  passes the public checks.
- 3 partial fixes that pass the public checks but leave part of the spec unmet:
  - CONF-04 `partial-independent-length-order`: env variables are applied by name length,
    not by path order.
  - INDEX-01 `partial-independent-stale-shared-terms`: an update keeps stale positions for
    terms that stay in the document.
  - SCHED-03 `partial-independent-invalid-minutes-keep-lock`: when a command returns invalid
    minutes, its lock is never released.
  Before this, no partial of these three tasks passed the public checks; now 1 of 4 does.
- `python -m benchmarks.x1_track_a.preflight` (local-subprocess): **PASS 24/24**, every task
  `alternatives=3`.
- New variants manifest sha256: `4f38ad60a8d009a98eed1e99f68fcc8ec49f53ec7ba24fc1691cf31a28f5f06a`
  (replaces `a1744ce9...` above). The Docker preflight and the curator run were not re-run in
  this session.
- `pytest tests/unit tests/contract`: 204 passed, 8 failed. The 8 failures are in
  `test_dev06_checks.py`, `test_dev06_live_source.py` and `test_dev_snapshot_checks.py`
  ("public inputs no longer match the draft"). They fail the same way on a clean checkout of
  `9c0e8bb` with the system `core.autocrlf=true`, and pass on an LF-only checkout, so they are
  a checkout line-ending issue, not this change.
- Model calls: 0.
