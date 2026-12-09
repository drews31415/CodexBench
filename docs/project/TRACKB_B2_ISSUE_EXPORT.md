# Track B B2 addendum: issue text export (DL-044)

> For the B2 curator session only. It adds one output to `TRACKB_B2_CURATOR_INSTRUCTIONS.md` and changes nothing else in it.

## Why

The development session needs each task's user request: the dataset's `problem_statement`, exactly as the dataset gives it. The development session cannot read the dataset itself, because the same rows hold `patch`, `test_patch` and `FAIL_TO_PASS`.

## What to write

For each of SWELIVE-P01 and SWELIVE-P03 through SWELIVE-P09 (P02 is excluded), write `public/<candidate_id>.issue.json`.

- **Source:** the same dataset revision `babb27e45e072219195db7a744bbf0d3c1a36e56`, row matched by `instance_id` = the registry `upstream_id`.
- **Field:** read only `problem_statement`. Do not open or copy any other field into this file.
- **Format:** a JSON object with exactly these four keys:

```json
{"candidate_id": "SWELIVE-P01",
 "dataset_revision": "babb27e45e072219195db7a744bbf0d3c1a36e56",
 "problem_statement": "<the field, unchanged>",
 "sha256": "<SHA-256 of problem_statement encoded as UTF-8>"}
```

- **Exact text:**
  - Do not trim, reflow, translate or redact the text.
  - Write the file as UTF-8 JSON. `json.dumps(..., ensure_ascii=False)` is fine.

## What to report

Report only the list of files written. Do not paste the issue text in the report.
