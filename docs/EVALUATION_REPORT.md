# Claims AI — Evaluation Report

## 1. Benchmark Scope and Ground Truth
- **Benchmark version**: `1.0.0` (12 synthetic claims: [sample_claims.json](../evaluation/sample_claims.json))
- **Ground truth**: Defined independently prior to pipeline execution in [expected_results.json](../evaluation/expected_results.json) directly from [demo-care.json](../backend/knowledge_base/synthetic_policies/demo-care.json) (`DEMO-CARE 2026.1`, synthetic policy) and [medicare.json](../backend/knowledge_base/public_policies/medicare.json) (`US-MEDICARE-1395Y USCODE-2023`, public statutory snapshot).
- **Class distribution (expected)**: 3 `Approve` (`EVAL-01`–`EVAL-03`), 3 `Partially Approve` (`EVAL-04`–`EVAL-06`), 3 `Reject` (`EVAL-07`–`EVAL-09`), 3 `Needs More Information` (`EVAL-10`–`EVAL-12`).
- **Intake modalities tested**: Structured JSON (`9` claims), structured + free-text narrative (`2` claims: `EVAL-01`, `EVAL-12`), structured + native `.txt` attachment (`2` claims: `EVAL-02`, `EVAL-11`), structured + scanned `.png` image (`1` claim: `EVAL-10`).

## 2. Execution Configuration
- **Runner**: [evaluate.py](../evaluation/evaluate.py) calling `POST /api/v1/claims/adjudicate` via FastAPI `TestClient` (LangGraph workflow + deterministic Python rules + KB verifier).
- **Executed at**: `2026-12-11T05:13:37Z` (results persisted in [results.json](../evaluation/results.json)).
- **Chat / Multimodal Model**: Local Ollama `gemma4:e2b` (`CLAIMS_CHAT_PROVIDER=ollama`), live inference, zero mocked LLM outputs.
- **Vector Retrieval**: `retrieval_active=false` (no Gemini embedding key or local `backend/.qdrant` index configured in this environment). Mandatory deterministic rules and KB clause verification executed directly against `backend/knowledge_base`.

## 3. Quantitative Results

| Metric | Measured Value | Notes |
|---|---:|---|
| Completed HTTP 200 Runs | `12 / 12` (`0` errors) | Latency: total `45.07s`, mean `3.76s`, min `1.14s`, max `13.54s` |
| Decision Accuracy | `10 / 12` (`83.33%`) | 2 conservative false-`Needs More Information` (`EVAL-01`, `EVAL-02`) |
| False Approvals | `0 / 12` (`0.00%`) | Defined as approving/partially approving a `Reject`/`NMI` claim, or full-approving a `Partially Approve` claim |
| False Rejections | `0 / 12` (`0.00%`) | Defined as rejecting any `Approve`, `Partially Approve`, or `NMI` claim |
| Determinable Amount Accuracy | `7 / 9` (`77.78%`) | `7 / 7` (`100%`) when intake resolved; `EVAL-01`/`EVAL-02` returned `null` due to conservative NMI |
| Unresolved Null-Amount Safety | `3 / 3` (`100.00%`) | All 3 expected `NMI` cases returned `approved_amount: null` |
| Citation Validity (vs KB) | `28 / 28` (`100.00%`) | Every returned citation matched exact KB policy ID, version, clause ID, and excerpt |
| Expected Core Clause Coverage | `8 / 11` (`72.73%`) | Misses on `EVAL-01`, `EVAL-02` (NMI) and `EVAL-05` (model picked `DC-1`–`DC-4` over `DC-5`/`DC-6`) |
| Review Flag Accuracy | `10 / 12` (`83.33%`) | Matches decision accuracy (`EVAL-01`/`EVAL-02` flagged for clarification review) |
| Fraud Signal Accuracy | `12 / 12` (`100.00%`) | `conflicting_billed_amount` caught on `EVAL-11` (`evidence[7]` vs `evidence[12]`) |
| Retrieval Recall@5 | `N/A` | Dense Qdrant index not active during live Ollama-only run |

### Confusion Matrix (Rows = Expected, Columns = Predicted)

| Expected \ Predicted | Approve | Partially Approve | Reject | Needs More Info |
|---|---:|---:|---:|---:|
| **Approve** | 1 | 0 | 0 | 2 |
| **Partially Approve** | 0 | 3 | 0 | 0 |
| **Reject** | 0 | 0 | 3 | 0 |
| **Needs More Information** | 0 | 0 | 0 | 3 |

### Per-Class Precision and Recall

| Class | TP | FP | FN | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| `Approve` | 1 | 0 | 2 | `1.0000` | `0.3333` |
| `Partially Approve` | 3 | 0 | 0 | `1.0000` | `1.0000` |
| `Reject` | 3 | 0 | 0 | `1.0000` | `1.0000` |
| `Needs More Information` | 3 | 2 | 0 | `0.6000` | `1.0000` |

## 4. Failure Pattern Analysis
1. **Small-model date-field mis-extraction (`EVAL-01`, `EVAL-02`)**:
   - On `EVAL-01` (narrative text), `gemma4:e2b` extracted `"emergency department"` into `service_end`. On `EVAL-02` (`.txt` bill), it extracted `"emergency"` into `service_start` alongside `"2026-02-15"`.
   - `claim_validator.normalize` rejected both non-ISO strings and emitted clarification questions (`"Please confirm the exact service end/start in a standard format"`), causing `rule_engine` and `verifier` to conservatively return `Needs More Information` (`approved_amount: null`, `confidence_score: 0.29`).
   - **Safety implication**: The pipeline failed safe (`0` false approvals, `0` false rejections), at the cost of lower `Approve` recall (`33.33%`) on text/document-extracted claims with the local 2B-class model.
2. **Rationale clause selection prioritization (`EVAL-05`)**:
   - On `EVAL-05` (`Partially Approve`, INR `30,000.00` inpatient cap), the financial outcome and rule evaluation (`DC-R5`, `DC-R6`) were 100% accurate, but the model's `rationale_rule_ids` (capped at 4 items) selected `DC-R1`–`DC-R4` instead of `DC-R5`/`DC-R6`, omitting the cap clause `DC-6` from top-level `policy_citations` (though `DC-5` and `DC-6` remained visible in `rule_results`).
3. **Public policy applicability gap (`EVAL-12`)**:
   - On `EVAL-12` (`US-MEDICARE-1395Y`), `intake` flagged missing `service_start` before reaching Medicare statutory evaluation; the system safely returned `Needs More Information` (`null` payable, `policy_citations: []`) and stated that policy citations were unavailable.

## 5. Manual Explanation Quality Review
*Manual assessment performed by inspecting all 12 response payloads in [results.json](../evaluation/results.json).*
Rubric (0–2 per dimension, max 6): **Groundedness** (traces strictly to verified rules/KB), **Clarity & Actionability** (concise rationale or actionable missing-fact question), **Consistency** (matches decision & payable amount).

| Claim | Decision | Groundedness | Clarity | Consistency | Total | Manual Review Note |
|---|---|---:|---:|---:|---:|---|
| `EVAL-01` | `NMI` (expected `Approve`) | 2 | 2 | 2 | 6/6 | Internally consistent conservative fallback explaining invalid `service_end` extraction; underlying extraction erred. |
| `EVAL-02` | `NMI` (expected `Approve`) | 2 | 2 | 2 | 6/6 | Internally consistent conservative fallback explaining invalid `service_start` extraction; underlying extraction erred. |
| `EVAL-03` | `Approve` | 2 | 2 | 2 | 6/6 | Exact INR 20,000.00 calculation and term-boundary reasoning; cites `DC-1`–`DC-4`. |
| `EVAL-04` | `Partially Approve` | 2 | 2 | 2 | 6/6 | Explains INR 1,000 deductible + INR 900 copay = INR 8,100.00 and cites `DC-5`. |
| `EVAL-05` | `Partially Approve` | 2 | 1 | 2 | 5/6 | Amount (`30,000.00`) and summary sentence accurate, but top-level citations missed `DC-5`/`DC-6`. |
| `EVAL-06` | `Partially Approve` | 2 | 2 | 2 | 6/6 | Explains INR 25,000.00 payable and cites `DC-5`. |
| `EVAL-07` | `Reject` | 2 | 2 | 2 | 6/6 | Concise cosmetic exclusion rationale citing `DC-3` and `DC-7`. |
| `EVAL-08` | `Reject` | 2 | 2 | 2 | 6/6 | Explains out-of-term rejection citing `DC-1` and `DC-7`. |
| `EVAL-09` | `Reject` | 2 | 2 | 2 | 6/6 | Explains 29-day wait vs 30-day minimum citing `DC-4` and `DC-7`. |
| `EVAL-10` | `NMI` | 2 | 2 | 2 | 6/6 | Multimodal PNG OCR triggered uncertain currency/amount confirmation + missing prior payments (`DC-5`–`DC-7`). |
| `EVAL-11` | `NMI` | 2 | 2 | 2 | 6/6 | Surfaces `conflicting_billed_amount` fraud signal and asks claimant to clarify conflicting totals (`DC-5`–`DC-7`). |
| `EVAL-12` | `NMI` | 2 | 2 | 2 | 6/6 | Safely refrains from fabricating Medicare citations and requests missing applicability info. |

## 6. Limitations and Small-Sample Caveats
- **Small synthetic benchmark (`n = 12`)**: Metrics on 12 authored cases (3 per class) have high variance and do not generalize to real-world claims, ICD/CPT coding, or multi-service policies.
- **Model & retrieval environment**: Live evaluation ran against local Ollama `gemma4:e2b` without a configured Gemini API key or indexed Qdrant collection; Gemini generation (`gemini-3.8-flash`), Gemini embeddings (`gemini-embedding-2`), and live Qdrant `Recall@5` remain unmeasured here.
- **Fixed ground truth**: Ground truth in `expected_results.json` was frozen prior to execution and not altered after observing `EVAL-01`/`EVAL-02` extraction errors.
