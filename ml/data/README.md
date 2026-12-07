# C1 dataset contract (Phase 0 preparation)

This folder holds the **planning artefacts** for the C1 classification pilot:
the data contract, the frozen label list, and the redaction verification rule.
It is **not** training code and is not importable by the backend.

## What goes here

| File | Purpose |
|---|---|
| `schema.json` | JSON Schema for one training/example row. |
| `label_map.json` | The frozen ten labels, generated from `ProjectType`. |
| `redaction_verification.md` | The corrected rule: what "verified redaction" actually requires. |
| `README.md` | This file: row format, splits, and the two gates. |

## Row format

One example per line (JSONL):

```json
{"text": "...", "label": "website", "split": "train", "source_id": "...", "client_key": "...", "synthetic": false, "generator": null, "redaction_manifest": "path/to/manifest.json"}
```

- `text` — the text to classify. Must be non-blank and at most 200000 characters.
- `label` — one of the ten values in `label_map.json`. No other value is valid.
- `split` — `train`, `validation` or `test`. The test split is held out and is never used for training or tuning.
- `source_id` — stable identifier for the source document or conversation.
- `client_key` — the grouping key used so all rows for one client/project land in the same split.
- `synthetic` — true when the row was generated rather than human-labelled.
- `generator` — for synthetic rows, the generator id and version; otherwise `null`.
- `redaction_manifest` — path to the manifest describing the redaction of the source. See the gate below.

## Label verification

`label_map.json` is generated from `app.models.enums.ProjectType`. The ten values are:

`general`, `website`, `mobile_app`, `saas`, `ecommerce`, `api`, `automation`, `book`, `brand`, `ai_ml`

The order is frozen. A new label is a spec change, not a data tweak: the enum and this file must change together, and the model's output order must be pinned.

## Splits and proportions

- Public data: 0–15% of rows. Public rows are **never** evidence of BriefReady quality.
- Synthetic data: 20–40%. Synthetic rows cover coverage, boundary cases, hard negatives and length noise. Each carries a `generator` id.
- Own labelled data: 50–70%. Every label needs roughly 20 real rows before it is counted as supported; report results separately for real-only and full-set macro-F1.

Every label must appear in every split where it is evaluable, with no `client_key` crossing a split boundary.

## Gate 1 — redaction verification

See `redaction_verification.md`. A manifest is a claim, not proof. The gate requires:

1. Zero residual PII detections in the redacted output, measured by an independent detector pass.
2. Independent verification (a second method or tool set, not a re-run of the same pattern).
3. Documented human review with a stated sample size and reviewer sign-off.

If any of the three is missing, the data is **not** cleared for use.

## Gate 2 — data approval

Even with redaction verified, real client text needs an explicit data-approval record: who approved, for which purpose, for which retention period, and under which agreement. Training on client text that has not been approved is out of scope for this phase.

## Colab

`ml/notebooks/02_c1_classification.ipynb` is untrained and unexecuted. It refuses to run unless both gates are recorded. No model is trained, downloaded, activated or deployed in Phase 0.