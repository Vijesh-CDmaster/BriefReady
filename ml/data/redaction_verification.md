# Redaction verification (corrected)

**A redaction manifest is not proof that data is safe.** It is a claim about
what a tool did. The gate is evidence about the *output*, plus independent
confirmation, plus human review.

## What is expected

Redacted text **should differ** from the raw text. Requiring the files to be
identical is wrong — that would mean nothing was redacted. The requirement is
on the redacted output, not on the diff between the two.

## Required evidence

1. **Zero residual detections in the redacted output.** Run an independent
   detector over the redacted output. Every detector used must report zero
   remaining PII findings for the entity types in scope. Record the counts,
   the entity types checked, and the tool and version.
2. **Independent verification.** The check must not be the same pattern that
   produced the redaction. Use a different method (different tool, a different
   pattern set, or a different model family) so a shared blind spot cannot
   hide a failure.
3. **Documented human review.** A named reviewer inspects a stated sample of
   the redacted output (state the sample size and how it was drawn), and signs
   off. Human review is not a formality: it is the check that catches what
   both automated passes missed.

## Recorded alongside the manifest

- Tool name and version that performed the redaction, and the entity types covered.
- Input file hash **before** redaction and output file hash **after**, so the
  transformation is reproducible and the files are what the manifest claims.
- Counts: number of detections made, number replaced, number left.
- The residual-detection result from step 1, including zero and the method used.
- Reviewer name, date, sample size and sign-off for step 3.
- Data-approval reference (who approved use of the data, for what purpose).

## Pass / fail

- **Pass:** zero residual detections by the independent pass, plus documented
  human review, plus the hashes recorded.
- **Fail:** any residual detection, or no independent verification, or no
  signed human review. The data is not cleared for training or for Colab.

A manifest with all of this is still only as good as its author. The gate is
satisfied by the evidence, never by the presence of the manifest file itself.