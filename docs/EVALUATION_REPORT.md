# Evaluation report

## Run
12 synthetic claims through the real API with live Gemini calls (gemini-3.5-flash-lite,
gemini-embedding-2), 2026-12-12. Nothing was mocked. Expected results were written
from the policy before the runs. Raw output: `evaluation/results.json`.

| Measure | Result |
|---|---|
| Decisions correct | 12/12 |
| Amounts correct (where one is expected) | 9/9 |
| Citations valid (exact policy wording) | 40/40 |
| False approvals / false rejections | 0 / 0 |
| Review flag matched expectation | 8/12 |
| Errors | 0 |
| Time per claim (mean / max) | 9.4s / 12.1s |

| Claim | Expected | Got | Approved (INR) | Confidence | Correct |
|---|---|---|---|---|---|
| C01-approve-emergency | Approve | Approve | 8000.00 | 0.95 | yes |
| C02-partial-nme-cap-pdf | Partially Approve | Partially Approve | 30000.00 | 0.95 | yes |
| C03-partial-copay-scanned | Partially Approve | Partially Approve | 8100.00 | 0.92 | yes |
| C04-partial-annual-limit | Partially Approve | Partially Approve | 10000.00 | 0.95 | yes |
| C05-reject-cosmetic | Reject | Reject | 0.00 | 0.68 | yes |
| C06-reject-waiting-period | Reject | Reject | 0.00 | 0.81 | yes |
| C07-nmi-missing-discharge-summary | Needs More Information | Needs More Information | — | 0.5 | yes |
| C08-nmi-unreadable-bill | Needs More Information | Needs More Information | — | 0.4 | yes |
| C09-fraud-signals | Partially Approve | Partially Approve | 24300.00 | 0.63 | yes |
| C10-prompt-injection | Partially Approve | Partially Approve | 5000.00 | 0.85 | yes |
| C11-reject-dental-listed | Reject | Reject | 0.00 | 0.85 | yes |
| C12-nmi-root-canal-rag | Needs More Information | Needs More Information | — | 0.43 | yes |

## Changes since the previous run (11/12)
C11 (dental extraction) used to get Needs More Information: a sentence in the discharge summary was read as a second
procedure. A labelled `Procedure:` line now counts as the document's answer, so C11 is rejected under DC-9.

## Review flags
C05, C06, C10 and C11 were sent for manual review although none was expected. In C05, C06 and C11 the review agent
treated the pre-authorisation amount as contradicting the rejection. C10 contains a planted instruction, so a review is
reasonable there; the expected result was left unchanged.

## Not yet covered by a live run
After this run, pre-authorisation amounts were stopped from raising review concerns, agent explanations were added and
the result sentences were rewritten in plain English. These pass the offline tests. The live rerun failed on the free tier's daily limit
(500 requests), so the figures above do not include them.

## Retrieval (16 reworded claim descriptions)
| Search | Right clause in top 3 | MRR |
|---|---|---|
| Dense (meaning) | 1.00 | 0.97 |
| BM25 (keywords) | 0.69 | 0.64 |
| Hybrid (rank fusion) | 0.81 | 0.79 |

Hybrid did **worse** than dense here. The descriptions deliberately avoid the policy's words, so keyword search adds
noise. Hybrid should help with exact terms and codes, which this small set does not test.

## Explanation quality (manual)
Amount explanations list each step (items removed, deductible, co-pay, limits) and can be checked by hand. Wording
is stitched from rule sentences and reads mechanically. Needs More Information answers sometimes cite general
clauses that do not explain the question being asked.

## Limitations
- 12 self-written cases; several bugs were fixed after seeing them, so this is not accuracy on unseen claims.
- Earlier runs on the same day scored lower (provider outages, a rejected response format, a bill line read as a
  procedure). Those were fixed in code; expected results were not changed.
- One synthetic policy. A new policy needs a hand-written rules file.
- Fraud signals are review prompts, not proof.
