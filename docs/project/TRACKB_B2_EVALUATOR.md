# Track B addendum: hidden-test evaluation (DL-044)

> For the track B curator session only. It uses the same kit as `TRACKB_B2_CURATOR_INSTRUCTIONS.md` and the evaluator `evaluation/track_b_curator.py` from this repository. Run everything inside the curator boundary.

## What the evaluator does

`evaluation/track_b_curator.py` judges one frozen patch from a development run with the dataset's hidden tests.

- It works in a new `--network none` container from the task's pinned image.
- It rebuilds the public base commit (environment commit plus public tests) and checks it is the run's base.
- It writes the agent's changed files.
- It resets every file that `test_patch` touches to the public base, then applies `test_patch`. The agent's own edits to those files never decide the verdict.
- It runs pytest on the test files and reads the calibrated test IDs from the JUnit report.
  - **functional** = every calibrated FAIL_TO_PASS passes.
  - **regression** = every calibrated PASS_TO_PASS passes.
- Only an `EvaluationResult` (statuses, hashes, a fixed reason code) leaves the kit. Test names and private content are never printed.

## 1. Write `private/<candidate_id>/eval.json`

For each of SWELIVE-P01 and SWELIVE-P03 through SWELIVE-P09, write `eval.json` from the saved dataset record (revision `babb27e45e072219195db7a744bbf0d3c1a36e56`).

```json
{"candidate_id": "SWELIVE-P01",
 "dataset_revision": "babb27e45e072219195db7a744bbf0d3c1a36e56",
 "test_patch": "<the dataset test_patch, unchanged>",
 "fail_to_pass": ["<FAIL_TO_PASS, as a list of pytest node IDs>"],
 "pass_to_pass": ["<PASS_TO_PASS, as a list>"]}
```

- Exactly these five keys.
- The dataset stores `FAIL_TO_PASS` / `PASS_TO_PASS` as JSON strings; decode them to lists.
- `private/<candidate_id>/gold.patch` already exists (the dataset `patch`). Keep it unchanged.

## 2. Calibrate each task once

Run from the repository root, with Docker available.

```
$env:PYTHONPATH="src;."
python -X utf8 -m evaluation.track_b_curator calibrate --kit <kit> --task SWELIVE-P01
```

- Calibration runs the hidden tests on the public base without and with `gold.patch`. It writes `private/<candidate_id>/calibration.json`.
- Only tests that behave as required count:
  - FAIL_TO_PASS tests that fail at the base and pass with gold.
  - PASS_TO_PASS tests that pass with gold.
- The output line gives the counts kept and dropped. Report the line as it is.
- A task where no FAIL_TO_PASS test qualifies stops with `TRACK_B_CURATOR_BLOCKED`. Report that, do not work around it.
- After any change to `eval.json` or to the evaluator code, calibrate again. An old calibration is refused.

## 3. Print the manifest hashes

```
python -X utf8 -m evaluation.track_b_curator manifest --kit <kit> --task SWELIVE-P01
```

Report the `TRACK_B_CURATOR_MANIFEST` line for each task.

## 4. Judge a Dev run

The run directory is `results/track-b-dev/<execute-...>/<run_id>/` in the repository checkout. The curator reads it; it never writes there.

```
python -X utf8 -m evaluation.track_b_curator evaluate --kit <kit> --task SWELIVE-P01 --run <run directory> --results <kit>/verdicts
```

The first Dev run to judge is `results/track-b-dev/execute-20261209T142434Z-f95a99c3/f95a99c3-310a-4598-9912-5d4e15560311` (SWELIVE-P01, condition E).

## What to report

For each step, report only the printed lines:

- `TRACK_B_CALIBRATED ...`
- `TRACK_B_CURATOR_MANIFEST ...`
- `TRACK_B_CURATOR_VERDICT ...`
- `TRACK_B_CURATOR_BLOCKED ...`

Also report the path of the written verdict file. Do not paste test names, test code or patch content.
