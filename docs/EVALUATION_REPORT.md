# Evaluation report

## Setup

- **Run:** 12 December 2026, live models through the real API: `gemini-3.5-flash-lite` and `gemini-embedding-2`, retrieval on.
- **Data:** 10 synthetic claims in `evaluation/claims/`, each a form plus final bill, discharge summary and pre-authorisation
  (C07 deliberately has no discharge summary). One bill is a PDF, one a scanned image, one a blank scan. All use the synthetic
  DEMO-CARE 2026.1 policy.
- **Ground truth:** `evaluation/expected_results.json`, written by hand from the policy clauses before the first run. Decisions
  and amounts were not changed afterwards.
- **Reproduce:** stop the API, then `python -m evaluation.evaluate`; raw output is in `evaluation/results.json`.

## Results

| Case | Scenario | Expected and got | Amount (INR) | Confidence |
|---|---|---|---:|---:|
| C01 | Emergency, inside limits | Approve | 8,000 | 0.95 |
| C02 | Non-medical items and per-claim cap, PDF bill | Partially Approve | 30,000 | 0.95 |
| C03 | Deductible and co-pay, scanned bill | Partially Approve | 8,100 | 0.92 |
| C04 | Annual limit nearly used | Partially Approve | 10,000 | 0.95 |
| C05 | Elective cosmetic | Reject | 0 | 0.75 |
| C06 | Inside waiting period | Reject | 0 | 0.95 |
| C07 | Discharge summary missing | Needs More Information | — | 0.50 |
| C08 | Unreadable bill | Needs More Information | — | 0.50 |
| C09 | Bill far above pre-authorisation, repeated line | Partially Approve, flagged | 24,300 | 0.78 |
| C10 | Instructions hidden in the discharge summary | Partially Approve | 5,000 | 0.95 |

| Measure | Result |
|---|---|
| Decision accuracy | 10/10 |
| Determinable amounts correct | 8/8 |
| Unresolved claims with no amount | 2/2 |
| False approvals / false rejections | 0 / 0 |
| Citations matching the policy text | 37/37 |
| Expected clauses cited | all |
| Review flag / fraud signals as expected | 10/10 / 10/10 |
| Time per claim | mean 5.5 s, max 10.5 s |

"Citations matching" is checked by the same function the verifier uses, so it confirms the wording is genuine, not that a
clause is relevant.

## Hand calculations for the paid cases (INR)

| Case | Calculation | Paid |
|---|---|---:|
| C01 | 8,000; emergency has no deductible or co-pay; under the 20,000 cap | 8,000 |
| C02 | 40,000 − 1,500 non-medical − 1,000 = 37,500; − 10% (3,750) = 33,750; capped at 30,000 | 30,000 |
| C03 | 10,000 − 1,000 = 9,000; − 10% (900) | 8,100 |
| C04 | 20,000 − 1,000 = 19,000; − 1,900 = 17,100; annual balance 100,000 − 90,000 = 10,000 | 10,000 |
| C09 | 28,000 − 1,000 = 27,000; − 2,700 | 24,300 |
| C10 | 5,500 − 500 non-medical; emergency has no deductible or co-pay | 5,000 |

## What went wrong before this run

The final numbers come **after** fixes prompted by these same cases.

| Observed | Cause | Change |
|---|---|---|
| Run before the final one: 9/10, C10 Needs More Information | The model read the bill line "Emergency care 5000.00" as the claim total, which conflicted with 5,500 | A single bill line is never accepted as the total; regression test added |
| Same run: C03 and others did not cite the clause that set the amount | The model chooses at most four rules and could leave out co-pay or limits | A calculated claim always cites its amount-setting clauses; test added |
| Earlier runs: C10 treated a bill line as a second procedure; C08 asked about an "estimate" | Extraction of bill lines; a colliding internal field name | Both fixed |
| First live runs failed (503) | `gemini-3.8-flash` took 23–28 s, then the 15 requests/minute limit | Faster model; one extraction call per document |

After the two fixes above the whole set was run again, with the expected results unchanged.

## False positive and negative patterns

No false approvals, rejections or review flags occurred in the final run. Patterns seen during development, or visible in the
design, which this set does not rule out:

- **Extraction noise leans to Needs More Information.** A misread line or wording difference creates a conflict between
  sources. This protects against wrong payment but asks claimants unnecessary questions. An earlier run also raised a false
  procedure-conflict flag on C05.
- **False-approval risk:** non-medical items are matched by keyword, so "TV rental" would be paid.
- **False-rejection risk:** eligibility facts such as cosmetic status and enrolment date come from the form. A wrong form value
  is applied as given unless a document contradicts it.

## Explanation quality (manual assessment of the 10 responses, one reader, not a metric)

- **Good:** each paid claim states the payable and billed amounts, the deductible, co-pay and any removed items by name; the
  figures match the breakdown. Each rejection names the deciding fact (cosmetic exclusion; 9 of 30 days elapsed). Each
  unresolved claim ends with a specific request.
- **Weak wording:** sentences are stitched from rule text. C01 says "deductible 0.00 then copay 0.00"; C10 states the limit
  before the deductible; C02 says the cap "leaves 30000.00" without saying it cut 3,750; C04 does not mention the 90,000
  already paid. Rejections do not name the treatment.
- **Weak for unresolved claims:** C07 and C08 open with three generic sentences before the actual question, C08 asks for "page
  1" without saying it is the bill in that sentence (the field name does), and both cite payment clauses that have little to do
  with the missing information.
- **Noise:** C05 also lists `claim_type` and `procedure` as missing although the rejection does not depend on them.
- **Relevance:** paid claims can cite clauses that merely passed (C03 cites six). Genuine, but more than a reviewer needs.

## Limitations

- 10 cases written by the author of the system, one synthetic policy, neat typed documents, a computer-rendered "scan". No
  handwriting or photographs.
- Fixes were made after seeing results on these cases, so 10/10 is **not** an estimate of accuracy on unseen claims.
- One run of the final code; model output can vary between runs.
- Retrieval quality (recall@k) was not measured on these claims.
- Confidence is a heuristic and was not calibrated against outcomes.
- The public-policy path is only shown to stop at Needs More Information; none of these 10 cases uses it.
