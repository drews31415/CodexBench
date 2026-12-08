# X1 track A Dev tasks: public side handoff

Status of this folder (2026-12-08). This note covers public material only.
No private suite, hidden test, curator output or model call was written, read or made while building it ([DL-039](../../docs/project/DECISION_LOG.md): X1, conditions A/B, `gpt-6-luna` low, `aah-policy-v3`).

## What exists

- 6 pure-Python repos in `repos/` (`X1-AUTH`, `X1-ORDER`, `X1-INGEST`, `X1-SCHED`, `X1-INDEX`, `X1-CONF`).
  - Each has 12 to 15 modules and about 1,000 to 1,011 module lines.
- 24 task packages `X1A-<REPO>-0N/`, each holding:
  - `task.json`: the public spec, `allowed_change_paths`, the family id and the check ids `<id>-P-FUNC` / `<id>-P-REG`;
  - `base/`: the baseline plus `public_checks/test_functional.py` and `test_regression.py`, written in unittest and read by `main-unittest-frames-v1`.
- Generation: `build.py` copies each repo into its tasks' `base/`. Rebuild with:

  ```
  PYTHONPATH="src;." python -m benchmarks.x1_track_a.build
  ```

- `variants/<task>.py`: 2 alternatives and 3 partial fixes per task (BQ05), as edit lists against `base/`.
  - These are author material. Keep them out of the agent workspace and out of the curator's view, per the curator instructions §1.
- `preflight.py`: the model-free preflight. It checks:
  - SPEC, ALLOWED_PATHS, BASE (drift, CRLF, ASCII, private names, stdlib shadowing), X1_STRUCTURE;
  - BQ09/BQ10 (static access), BQ12 (family uniqueness against Main), BQ13;
  - FRAMES parser compatibility;
  - BQ07: two baseline runs that must match, with FUNC FAIL and REG PASS;
  - VARIANTS: alternatives pass both public suites; partials are recorded.

  Its report feeds `evaluation/x1_gate.gate_task` and `amd02_gate.bq04_06`.
- `tests/unit/test_x1_track_a_preflight.py`: 15 tests, including a synthetic task and the gate hand-off.

## Verification run

| Command | Result |
| --- | --- |
| `PYTHONPATH="src;." python -m benchmarks.x1_track_a.preflight --output <scratch>/x1-dev-report.json` | PASS 24/24, transport `local-subprocess`, `model_calls` 0, report sha256 `66a46971...2a36b2` |
| same with `--docker` | see the "Docker run" line below |
| `pytest tests/unit/test_x1_track_a_preflight.py` | 15 passed |
| `pytest tests/unit tests/contract` | 114 passed |

Reports are in the authoring session's scratchpad, not in Git (`results/` policy): `C:\Users\dldls\AppData\Local\Temp\claude\s\431743732186\scratchpad\x1-dev-report*.json`. Regenerate them with the commands above rather than trusting the copies.

Docker run: only `--docker X1A-AUTH-01` was completed (PASS, `docker-pinned-image`). The full 24-task Docker run was stopped so it can be redone after the report-shape changes below.

## Not done yet: the interface the parent session asked for (AMD-01 shapes)

1. **Dev report shape.**
   - The preflight report already has `tasks.<id>.variants.<name>.{kind, public_pass}` and `tasks.<id>.checks` with BQ07/09/10/12/13.
   - It still needs:
     - `profile: "x1-objective-dev-v1"`;
     - a `variants_manifest_sha256`, computed over the materialized variant files;
     - the Docker identity when the run uses `--docker`.
2. **Instruction check for X1.**
   - The Main `CuratorKit.judge` requires top-level public function signatures to be identical.
   - The specs for X1A-CONF-03 and X1A-INGEST-01 explicitly allow adding optional arguments. Their alternatives add `refs=None` and `delimiter=","`.
   - Under the Main rule, those alternatives would be marked INSTRUCTION_VIOLATION and judged wrongly.
   - The X1 judge needs a rule that accepts appended parameters only when they have defaults, and only where the mandatory text allows optional arguments. The preflight should apply the same rule to the alternatives.
3. **`evaluation/x1_curator.py` (new; do not change `amd01_curator`).** It needs these modes:
   - `pack`: writes per-task `task.json`, `baseline/` (= `base/`), `reference/` (= `base/` plus one chosen alternative, recorded in `x1-kits.json`) and an empty `curator_tests/`. It also writes `x1-variants/<task>/<variant>/`, copies of both X1 instruction files, and empty `x1-suites/` and `x1-reviews/` folders.
   - `evaluate`: an `X1Kit(CuratorKit)` that reads X1 tasks plus `amd01_curator.evaluate_kit`-shaped output, with profile `x1-curator-v1` and `dev_report_sha256`.
   - `hashes`, `suites` and `reviews`: verdict keys BQ01, BQ04, BQ05, BQ11 and X1_STRUCTURE.
4. Then the operator runs, in order:
   1. the preflight with `--docker --output`;
   2. `x1_curator pack`;
   3. the curator session;
   4. `x1_curator evaluate`, twice;
   5. `python -m evaluation.x1_gate accept --runs r1 r2`;
   6. `python -m evaluation.x1_gate gate --dev-report ... --curator-report r1`;
   7. the reviewer session for AWAIT_REVIEW tasks.

Columns: modules/lines are the repo totals; alternatives are counted as public-passing; partials are counted as passing public / written.

| Task | Family | Allowed paths | Modules/lines | Alternatives | Partials |
| --- | --- | --- | --- | --- | --- |
| X1A-AUTH-01 | auth-token-cutoff-on-role-change | sessions, tokens, users | 14/1008 | 2 | 1/3 |
| X1A-AUTH-02 | auth-unicode-username-folding | audit, identity, users | 14/1008 | 2 | 1/3 |
| X1A-AUTH-03 | auth-login-hash-upgrade | hashing, sessions, users | 14/1008 | 2 | 1/3 |
| X1A-AUTH-04 | auth-deny-rules-and-role-cycles | policy, roles | 14/1008 | 2 | 1/3 |
| X1A-CONF-01 | conf-list-append-and-unset | config, layers | 13/1003 | 2 | 1/3 |
| X1A-CONF-02 | conf-interpolation-after-merge | config, interpolate | 13/1003 | 2 | 1/3 |
| X1A-CONF-03 | conf-derived-secret-redaction | config, diff, redact | 13/1003 | 2 | 1/3 |
| X1A-CONF-04 | conf-env-typed-list-indices | coerce, envmap | 13/1003 | 2 | 0/3 |
| X1A-INDEX-01 | index-delete-update-consistency | index, postings | 15/1001 | 2 | 0/3 |
| X1A-INDEX-02 | index-phrase-stopword-gaps | query_parser, search, tokenizer | 15/1001 | 2 | 1/3 |
| X1A-INDEX-03 | index-accent-insensitive-highlight | highlight, textnorm | 15/1001 | 2 | 1/3 |
| X1A-INDEX-04 | index-field-boost-stable-paging | scoring, search | 15/1001 | 2 | 1/3 |
| X1A-INGEST-01 | ingest-multiline-quoted-records | csvparse, textutil | 15/1004 | 2 | 1/3 |
| X1A-INGEST-02 | ingest-normalized-key-conflicts | dedupe, pipeline, report | 15/1004 | 2 | 1/3 |
| X1A-INGEST-03 | ingest-row-issue-aggregation | pipeline, report, validate | 15/1004 | 2 | 1/3 |
| X1A-INGEST-04 | ingest-sink-batch-retry | pipeline, sinks | 15/1004 | 2 | 1/3 |
| X1A-ORDER-01 | order-coupon-allocation-tax-base | invoices, money | 14/1004 | 2 | 1/3 |
| X1A-ORDER-02 | order-cumulative-partial-refunds | orders, refunds | 14/1004 | 2 | 1/3 |
| X1A-ORDER-03 | order-coupon-use-reservation | coupons, orders | 14/1004 | 2 | 1/3 |
| X1A-ORDER-04 | order-tax-inclusive-regions | invoices, tax | 14/1004 | 2 | 1/3 |
| X1A-SCHED-01 | sched-cron-day-or-semantics | cronexpr, planner | 12/1011 | 2 | 1/3 |
| X1A-SCHED-02 | sched-blackout-deferral | blackout, history, scheduler | 12/1011 | 2 | 1/3 |
| X1A-SCHED-03 | sched-lock-release-on-failure | executor, locks | 12/1011 | 2 | 0/3 |
| X1A-SCHED-04 | sched-dependency-same-slot | history, runqueue, scheduler | 12/1011 | 2 | 1/3 |

Each partial is meant to fail at least one curator check. A partial that passes public is the intended BQ05 shape, because the public checks are incomplete on purpose. Partials that fail public are still recorded as BQ05 material.

## Still open: curator (separate session, separate provider, per `docs/project/X1_CURATOR_SUITE_INSTRUCTIONS.md`)

1. **Kit packer does not exist yet.** The curator kit needs, per task, `task.json`, `baseline/` (= `base/`) and `reference/`. No tool builds it, and no variant is marked as the reference.
   - The operator must pick one alternative per task as `reference/`, or have a reference written. Applying it is a call to `preflight.apply_edits`.
   - The kit must not contain `variants/` or the other alternative.
2. Write `curator_tests/test_functional.py` and `test_regression.py` for all 24 tasks against the public spec, then run the instructions' §4 self-check.
3. Judge in Docker, twice, for DL-038 acceptance:
   - the private suites against every alternative and partial (`x1_gate.gate_task` with the curator results);
   - BQ02/03/05/08 from the curator side.
   - An alternative that fails private checks needs the §5 AMD-02 revision round.

## Still open: non-author reviewer (BQ14, a different session from both the author and the curator)

- Read each `task.json` against `base/` for ambiguity, especially:
  - SCHED-02: deferral merge and `deferred_from`;
  - SCHED-04: same-slot dependency and the Kahn tie-break;
  - CONF-02: the `$${` escape and cycle message format;
  - INGEST-03: issue order.
- **CONF-01 vs the Main family `preview-policy-layer-precedence`.** Both involve layered precedence. BQ12 passes on family ids only, so a human must confirm the underlying bug is distinct (AGENTS.md §7: no shared bug family across Dev and Main).
- **Independence concern.** The authoring session wrote both the tasks and all alternatives and partials. AMD-02 may want at least one alternative per task re-derived by a non-author from the public spec before freezing.

## Still open: operator / harness

- **Live BQ09/BQ10.** The preflight checks access statically: suites import only `base/` modules and stdlib, with no private path names. The live MXC sandbox probe (agent cannot read `variants/`, `curator_tests/` or the reference) has not been run.
- **Runner wiring.** `benchmarks/main_public/public_runner.py` and `qualify.py` only know Main ids. X1 tasks need registering there, or an X1 runner entry, before slots can run.
- **Uncommitted dependencies.** This branch relies on files that exist only uncommitted in the main checkout:
  - `benchmarks/main_public/public_frames.py`
  - `evaluation/amd02_gate.py`
  - `evaluation/x1_gate.py`
  - `configs/policy/aah-policy-v3.json`

  They were deliberately left out of these commits, so they need to land first, or together with this branch.
- **Manifest freeze.** After curator, review and any AMD-02 rounds, record the task, base and spec hashes (the preflight report's `base_files_sha256`, `public_spec_sha256` and `condition_inputs_sha256`) in the X1 manifest. Any later edit to a task means a new version (AGENTS.md §7).
