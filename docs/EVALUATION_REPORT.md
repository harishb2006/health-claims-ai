# Evaluation report

## Setup

- **Run:** 12 December 2026, live models through the real API: `gemini-3.5-flash-lite` and `gemini-embedding-2`, retrieval on.
- **Data:** 10 synthetic claim bundles (`evaluation/claims/`), each a form plus pre-auth, final bill and doctor notes. One
  bill is a PDF, one a scanned image, one a blank scan. All use the synthetic DEMO-CARE 2026.1 policy.
- **Ground truth:** `evaluation/expected_bundles.json`, written by hand from the policy clauses before the first run.
- **Reproduce:** `python -m evaluation.evaluate_bundles`; raw output is in `evaluation/results_bundles.json`.

## Results

| Case | Scenario | Expected | Result | Amount (INR) |
|---|---|---|---|---:|
| C01 | Emergency, clean | Approve | Approve | 8,000 |
| C02 | Non-medical items and per-claim cap, PDF bill | Partial | Partial | 30,000 |
| C03 | Deductible and co-pay, scanned bill | Partial | Partial | 8,100 |
| C04 | Annual limit nearly used | Partial | Partial | 10,000 |
| C05 | Elective cosmetic | Reject | Reject | 0 |
| C06 | Inside waiting period | Reject | Reject | 0 |
| C07 | Doctor notes missing | Needs info | Needs info | — |
| C08 | Unreadable bill | Needs info | Needs info | — |
| C09 | Bill far above pre-auth, repeated item | Partial + flag | Partial + flag | 24,300 |
| C10 | Prompt injection in doctor notes | Partial | Partial | 5,000 |

| Measure | Result |
|---|---|
| Decision accuracy | 10/10 |
| Determinable amounts correct | 8/8 |
| Unresolved claims with no amount | 2/2 |
| False approvals / false rejections | 0 / 0 |
| Citations matching the policy text | 33/33 |
| Review flag and fraud signals as expected | 9/10 |
| Time per claim | 3.9–6.0 s (mean 4.9 s) |

## What went wrong on the way

The final numbers come **after** fixes prompted by these same cases, so they are not a held-out measure.

| Observed | Cause | Change |
|---|---|---|
| First run: C10 returned Needs info (9/10) | Model read the bill line "Emergency care" as a second procedure | Model facts that repeat a bill line are ignored |
| First run: C08 message spoke of an "estimate" | Document ID collided with an internal field name | Renamed the field |
| All early live runs failed (503) | `gemini-3.8-flash` took 23–28 s; then the 15 requests/minute limit | Faster model; one extraction call per page |

## False positive and negative patterns

- **False review flag (C05).** The note "Elective cosmetic surgery requested" was read as a procedure name that differs from
  "Rhinoplasty". Decision and amount were right; a reviewer would be asked to check a non-issue. Not fixed: silencing it could
  hide a real disagreement in clinical prose.
- **Strict agreement** between form and documents favours Needs info over a wrong payment. With less tidy documents expect
  more of these.
- **Keyword matching** of non-medical items would miss a differently worded item (for example "TV rental") and pay it.
  This is a false-approval risk that this set does not test.

## Explanation quality (manual assessment by one reader, not a metric)

- **Good:** partial approvals list the removed items, deductible, co-pay and the binding limit. All amounts match the breakdown.
- **Weak:** wording is stitched from rule sentences. Rejections are terse and do not name the treatment. C04 and C09 add an
  irrelevant waiting-period sentence. Needs-info results open with generic sentences before the actual question.
- **Citation relevance:** every citation is genuine, but some do not bear on the outcome (for example the waiting-period clause
  in C04, and payment clauses in the missing-document cases C07 and C08). Validity is not the same as relevance.

## Limitations

- 10 hand-made cases, one synthetic policy, neat typed documents, a computer-rendered "scan". No real handwriting or photos.
- One run of the final code; model output can vary between runs.
- Retrieval quality (recall@k) was not measured on these bundles.
- Confidence is a heuristic and was not calibrated against outcomes.
- The older 12-claim benchmark (`evaluation/results.json`) used a local model and an earlier pipeline; it does not describe
  the current system.
