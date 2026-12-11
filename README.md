# health-claims-ai

## Project layout

The tree below is the target layout. Add each path when its milestone delivers working code, data, or documentation. Through M03, the implemented services are document processing, embedding, and policy indexing.

```text
claims-ai/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── schemas/
│   │   ├── services/
│   │   │   ├── document_processor.py
│   │   │   ├── entity_extractor.py
│   │   │   ├── embedding_service.py
│   │   │   ├── policy_indexer.py
│   │   │   ├── retrieval_service.py
│   │   │   ├── rule_engine.py
│   │   │   ├── adjudicator.py
│   │   │   ├── verifier.py
│   │   │   └── confidence.py
│   │   ├── pipeline/adjudication.py
│   │   └── main.py
│   ├── knowledge_base/
│   │   ├── public_policies/
│   │   ├── synthetic_policies/
│   │   ├── structured_rules/
│   │   └── historical_examples/
│   ├── scripts/index_policies.py
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/{components,pages,services,hooks,types}/
│   └── package.json
├── evaluation/{sample_claims.json,expected_results.json,evaluate.py,results.json}
├── docs/{REQUIREMENTS.md,ARCHITECTURE.md,EVALUATION_REPORT.md,DEMO_SCRIPT.md}
├── README.md
└── .gitignore
```

LangChain uses local Ollama `gemma4:e2b` for text extraction and visual transcription by default. LangGraph will coordinate the adjudication pipeline when its stages exist. Python owns policy calculations.

## Run locally

Start the API from the project root with `backend/venv/bin/python -m uvicorn backend.app.main:app --reload`. Start Vite with `npm --prefix frontend run dev`.

## M03 local indexing

Run from the repository root using Python 3.12. Install dependencies with `python -m pip install -r backend/requirements.txt`. Copy `backend/.env.example` to `backend/.env` and set the server-side Gemini key for provider-backed runs.

```bash
python -m unittest discover -s backend/tests -v
python -m backend.scripts.index_policies
```

The indexing command sends manifest-listed clause and example text to Gemini. It writes named dense and BM25 sparse vectors into local Qdrant storage at `backend/.qdrant`. Repeat the command for the same corpus to upsert stable IDs. For a changed corpus or embedding model, build a fresh collection with `--collection claims_m03_v2` and use it after a successful run. The previous collection stays available. BM25 uses corpus document frequencies, mean document length, k1=1.2 and b=0.75. Query terms must use the same tokenizer and term indices with unit weights.

Claim extraction accepts a bounded stream (5 MiB), declared MIME type and filename. It reads native PDF text first and optionally calls the configured chat model for textless pages and JPEG/PNG images. Visual results carry an uncertainty flag. Page numbers start at 1. Extracted claim pages stay in request memory. The indexer reads only knowledge-base files.

## M04 hybrid retrieval

Call `retrieve` in `backend/app/services/retrieval_service.py` with the indexed Qdrant client, collection, GeminiEmbeddings.embed, ClaimIntake, selected policy ID and version. The service searches binding clauses by default. Pass `history=True` in a separate call for advisory examples. The caller selects the applicable policy version.

Both branches filter on policy ID, version, source type and binding status before ranking. Each searches up to four times the requested limit. Cosine scores below 0.45 and BM25 scores below 0.5 are filtered as a preliminary heuristic. Reciprocal rank fusion sums 1/(60 + one-based rank) across retained lists. Results preserve the source excerpt, locator, provenance and per-branch scores. Empty results mean no candidate cleared the search criteria. Mandatory rule checks still run independently in the later adjudication pipeline.

Run `backend/venv/bin/python -m unittest backend.tests.test_retrieval -v` for offline verification. To exercise Gemini against the existing M03 local index, configure the same model and key used for indexing and set `CLAIMS_LIVE_RETRIEVAL=1` when running that command. This makes a provider request.

## M05 claim intake

Use `extract_claim(claim, pages)` from `backend.app.services.entity_extractor`. Pass a validated `ClaimIntake` and, for attachments, a mapping from each declared document ID to the pages returned by the M03 document processor. A structured-only submission runs locally. Text extraction invokes the configured chat model per source. With Ollama running on `127.0.0.1:11434`, confirm `gemma4:e2b` appears in `ollama list`. Local generation requires no API key. To select Gemini explicitly, set `CLAIMS_CHAT_PROVIDER=gemini` and configure its key. Dense retrieval and indexing continue to use the separately configured Gemini embedding model.

The assessment returns typed entities, field-level source observations, a date-matched policy version when determinable, and clarification questions. For example, when the form and invoice give different totals, the assessment preserves both observations and leaves the billed amount null. Confirmed zero prior payments and unknown prior payments remain distinct. Scanned values retain uncertainty until corroborated. The Medicare snapshot requires separate applicability evidence.

Run `backend/venv/bin/python -m unittest backend.tests.test_extraction -v` from the repository root. Set `CLAIMS_LIVE_EXTRACTION=1` to include the live synthetic text and image smoke tests against the selected chat provider.

## M06 deterministic rules

Pass the M05 assessment to `backend.app.services.rule_engine.evaluate_rules`. It reads the selected Demo Care version's binding rules and clause text directly. The result carries a constrained decision, payable amount, rule-level citations, financial breakdown, outstanding questions and evidence-linked review signals. Evidence references such as `evidence[2]` identify observations in the same intake assessment. No model or vector store is needed.

The single-service demo recognizes explicit inpatient, emergency and confirmed other categories. Ambiguous classification, an unresolved version or unknown required payment inputs yield Needs More Information. The public Medicare snapshot currently lacks the applicability facts needed to establish a payable decision. An explicitly identified Demo Care version can establish an out-of-term rejection; an unversioned claim outside known terms needs clarification. Money inputs must be whole paise below 10¹⁸ currency units. Deductible and rounded copay apply before the service and annual caps.

Run `backend/venv/bin/python -m unittest backend.tests.test_rules -v` to reproduce the rule checks. The INR 51,000 inpatient fixture with INR 75,000 already paid yields INR 25,000 payable after both caps.

## M07 policy-grounded explanation

Call `adjudicate(intake, rules, hits)` with the M05 intake assessment, M06 rule assessment and M04 ranked evidence for the same claim and policy version. The selected chat model receives the normalized facts, mandatory rule findings, retrieved clauses and separately labeled historical examples. It proposes the outcome and selects the rule explanations and clause IDs that support its rationale. Python renders those statements with their original wording and copies amounts and review flags from the rule assessment.

The service validates the selection and can request one correction. A second invalid response produces a draft labeled `rule_fallback` with a reason. A provider outage raises `AdjudicationError`. An unresolved policy can have an empty citation list. This draft is input to the later verification and confidence stage.

Run `backend/venv/bin/python -m unittest backend.tests.test_adjudicator -v` for the offline tests. To exercise all four synthetic outcomes with local Gemma, set `CLAIMS_CHAT_PROVIDER=ollama` and `CLAIMS_LIVE_ADJUDICATION=1` for that command. Selecting `CLAIMS_CHAT_PROVIDER=gemini` uses the configured Gemini key.

## M08 verification and confidence

Call `verify_adjudication(intake, rules, draft, hits)` from `backend/app/services/verifier.py`. It loads the manifest-referenced policy documents from `backend/knowledge_base`, verifies every citation against the applicable policy ID, version, clause ID, exact excerpt, and page metadata, confirms rationale rule IDs and reasoning match deterministic rule findings, checks decision-vs-amount consistency, preserves fraud signals and human-review flags, and safely downgrades unsupported or contradictory drafts to `Needs More Information` with `approved_amount=None`. Context mismatches raise `VerificationError` and damaged policy sources raise `PolicyDataError` instead of being masked as missing claimant facts. Unresolved claims retain empty citations and explicitly state why citations are unavailable.

`backend/app/services/confidence.py` computes a documented 0–1 heuristic score (rounded to two decimal places, never a calibrated probability) from four weighted components: completeness (0.30), consistency (0.25), source certainty (0.20), and verified policy support (0.25), scaled down for unresolved `Needs More Information` decisions and verification downgrades.

Run `backend/venv/bin/python -m unittest backend.tests.test_verifier -v` for offline verification and adversarial tests. Set `CLAIMS_LIVE_VERIFICATION=1` with `CLAIMS_CHAT_PROVIDER=ollama` to include the live four-outcome verification smoke test.

## M09 FastAPI service and LangGraph pipeline

`backend/app/pipeline/adjudication.py` compiles the M03–M08 LangGraph workflow (`extract_documents` → `extract_entities` → `retrieve_evidence` → `evaluate_deterministic_rules` → `adjudicate_explanation` → `verify_decision`). `backend/app/main.py` manages client lifecycles, restrictive CORS (`CLAIMS_CORS_ORIGINS`), timeouts (`CLAIMS_REQUEST_TIMEOUT_SECONDS`), validation error sanitization, and OpenAPI schemas.

Endpoints exposed in `backend/app/api/`:
- `GET /health` — liveness check (`{"status": "ok"}`).
- `GET /api/v1/policies` — synthetic and public policy catalog with provenance, effective dates, clauses, and unsupported notes.
- `GET /api/v1/demo/claims` — synthetic demonstration samples covering all four outcomes plus edge cases.
- `POST /api/v1/documents/extract` — bounded multipart upload (`<= 5 MiB`, TXT, native/scanned PDF, JPEG/PNG) returning extracted pages and uncertainty flags in request memory.
- `POST /api/v1/claims/adjudicate` — accepts `application/json` (`ClaimIntake`) or `multipart/form-data` (`claim` JSON + optional `files`) and returns schema-validated `AdjudicationResponse`.
- `POST /api/v1/claims`, `GET /api/v1/claims`, `GET /api/v1/claims/{record_id}`, `DELETE /api/v1/claims/{record_id}` — creates a claim in MongoDB (`CLAIMS_MONGODB_URI`, `CLAIMS_MONGODB_DATABASE`, defaulting to `mongodb://127.0.0.1:27017` and `claims_ai`), runs the LangGraph workflow in the background while persisting real per-stage progress, and queries/deletes saved records while keeping uploaded files in request memory only.

Start the API locally with `backend/venv/bin/python -m uvicorn backend.app.main:app --reload` and open `http://127.0.0.1:8000/docs` for Swagger UI. Run `backend/venv/bin/python -m unittest backend.tests.test_api -v` for offline API integration tests, or set `CLAIMS_LIVE_API=1` with local Ollama (`CLAIMS_CHAT_PROVIDER=ollama`) to run the live endpoint smoke test.

## M10 frontend dashboard

`frontend/` implements a responsive React/TypeScript claim intake and adjudication dashboard (`frontend/src/{components,pages,hooks,services,types}/`). Copy `frontend/.env.example` to `frontend/.env` if overriding `VITE_API_BASE_URL` (defaults to `http://127.0.0.1:8000`; never place API keys in client environment variables).

Start the Vite dev server with `npm --prefix frontend run dev`, or verify lint, unit tests, and production build with:

```bash
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
```

## M11 evaluation benchmark

`evaluation/sample_claims.json` and `evaluation/expected_results.json` define 12 synthetic benchmark claims (3 per outcome, including native `.txt`, scanned `.png`, conflicting invoice, and public Medicare cases). Run the live pipeline benchmark with:

```bash
backend/venv/bin/python -m evaluation.evaluate
```

This writes `evaluation/results.json` and computes decision accuracy, confusion matrix, per-class precision/recall, false approval/rejection counts, amount accuracy, citation validity, fraud-signal accuracy, and latency. Measured findings and manual explanation review notes are recorded in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md).

### Policy library

Open **Policies** below **Home**. Select a policy name to read its indexed clauses or search within that version. Results show the clause ID, page when available, and reciprocal rank fusion score. The catalog also works before the built-in index is seeded. To search built-in policies, run the existing policy indexing command before starting the API.

For uploads, configure `CLAIMS_POLICY_ADMIN_KEY` and the existing embedding settings in `backend/.env`, then restart the API. Enter the admin key in the upload form for each request. Use synthetic policy wording in a UTF-8 TXT or a PDF with selectable text on every page. Blank lines can separate clauses. Longer blocks are automatically split on the same page into passages of up to 4,000 characters. Continuations have a numbered suffix such as `~2`. An optional leading identifier such as `[BEN-1]` preserves the original clause ID. Other clauses receive stable page-based IDs. Limits are 32 MiB per PDF, 5 MiB per TXT, 12 PDF pages, and 100 indexed passages per version.

The server publishes a version after Qdrant acknowledges every batch. Repeating an identical upload returns the existing version. Changed wording or metadata requires a new version. Built-in policy IDs are reserved. Uploaded policies appear as **Searchable only** and claims against them return **Needs More Information**. Keep the local SQLite catalog (`CLAIMS_POLICY_CATALOG_PATH`, default `backend/.policy-library.sqlite3`) together with the Qdrant collection ending in `_uploads` when backing up the library. Claim documents use separate request-scoped extraction.

The API exposes the catalog and authenticated multipart upload at `GET/POST /api/v1/policies`. For a policy ID and version, append `/{policy_id}/{version}/clauses`, `/search?q=...` or `/progress` to the catalog path for indexed clauses, scored hits or acknowledged upload counts.


### Checking claim progress and demo outcomes

Select a demo in **New Claim** to attach its synthetic TXT bill, then choose **Create**. The detail screen polls until the saved decision or a processing error arrives. Each bill contains the charge and treatment from its sample. Explicitly labelled bill fields retain their source page and wording. The extractor processes free text separately. Conflicting charges still require clarification. The six scenarios cover all four decisions under the built-in policies. Uploaded policy versions are searchable only.
