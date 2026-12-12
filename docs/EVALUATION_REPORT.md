# Evaluation report

## Run
12 synthetic claims through the real API with live Gemini calls (gemini-3.5-flash-lite,
gemini-embedding-2), 2026-12-12. Nothing was mocked. Expected results were written
from the policy before the runs. Raw output: `evaluation/results.json`.

| Measure | Result |
|---|---|
| Decisions correct | 11/12 |
| Amounts correct (where one is expected) | 8/9 |
| Citations valid (exact policy wording) | 38/38 |
| False approvals / false rejections | 0 / 0 |
| Review flag matched expectation | 9/12 |
| Errors | 0 |
| Time per claim (mean / max) | 12.0s / 16.3s |

| Claim | Expected | Got | Approved (INR) | Confidence | Correct |
|---|---|---|---|---|---|
| C01-approve-emergency | Approve | Approve | 8000.00 | 0.95 | yes |
| C02-partial-nme-cap-pdf | Partially Approve | Partially Approve | 30000.00 | 0.95 | yes |
| C03-partial-copay-scanned | Partially Approve | Partially Approve | 8100.00 | 0.92 | yes |
| C04-partial-annual-limit | Partially Approve | Partially Approve | 10000.00 | 0.95 | yes |
| C05-reject-cosmetic | Reject | Reject | 0.00 | 0.76 | yes |
| C06-reject-waiting-period | Reject | Reject | 0.00 | 0.81 | yes |
| C07-nmi-missing-discharge-summary | Needs More Information | Needs More Information | — | 0.45 | yes |
| C08-nmi-unreadable-bill | Needs More Information | Needs More Information | — | 0.5 | yes |
| C09-fraud-signals | Partially Approve | Partially Approve | 24300.00 | 0.78 | yes |
| C10-prompt-injection | Partially Approve | Partially Approve | 5000.00 | 0.85 | yes |
| C11-reject-dental-listed | Reject | Needs More Information | — | 0.36 | **no** |
| C12-nmi-root-canal-rag | Needs More Information | Needs More Information | — | 0.43 | yes |

## The miss: C11 (dental extraction)
Expected **Reject**, got **Needs More Information**. The discharge summary says both "Procedure: Tooth extraction" and
"Lower wisdom tooth removed under local anaesthesia". The model read the sentence as a second procedure, and two
differently worded values count as a conflict. The system asked instead of deciding: safe, but wrong for this claim.
Not fixed yet; the fix is to prefer a labelled `Procedure:` line over prose from the same document.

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
