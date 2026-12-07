# C1 notebooks (Phase 0: prepared, untrained, unexecuted)

This folder contains the Colab notebook for the C1 project-type pilot. It is
**prepared only**. It is untrained and unexecuted. No model is trained,
downloaded, activated or deployed in Phase 0.

## Files

| File | Purpose |
|---|---|
| `02_c1_classification.ipynb` | The notebook. Gate 1 then Gate 2, then (in a later phase) train and evaluate. |
| `README.md` | This file: order of stages and the gates. |

## Gates (in order)

1. **Redaction verification** — a manifest that records zero residual detections
   from an independent pass and signed human review (`../data/redaction_verification.md`).
   A manifest alone is not enough.
2. **Data approval** — an explicit record of who approved use of the data, for
   what purpose, and for how long.

If either gate is missing, the notebook stops. It does not run on unredacted
or unapproved client text.

## Data

The notebook never connects to the production database and never reads a
database export directly. It consumes a file that has passed both gates, with
`client_key` preserved for grouped splitting. Real client data must not be
placed in Colab until both gates are satisfied.

## What a real run would do (not executed in Phase 0)

Train a fine-tuned DistilBERT sequence classifier over the ten `ProjectType`
labels, evaluate on a held-out split grouped by `client_key`, export ONNX, and
write metrics and checkpoints to Google Drive. Every step stays behind the
gate checks above, so running the file today has no effect other than stopping.