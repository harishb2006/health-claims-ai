# Claims AI — GenAI healthcare claims adjudication

An operator fills a claim form and uploads the **final itemised bill**, **discharge summary** and **pre-authorisation**.
The service returns **Approve / Partially Approve / Reject / Needs More Information** with reasoning, cited policy clauses,
an amount breakdown, a confidence score and review flags. All data is synthetic. This is a demonstration, not a production
insurer or a clinical decision system.

![Claim result](docs/screenshots/claim-result.png)

## How it works

```
Claim form + 3 documents
 → 1 Intake check            are the required documents attached?
 → 2 Digitisation            native text; Gemini vision for scans and photos
 → 3 Extraction              facts with their source; do form and documents agree?
 → 4 Policy RAG              Qdrant dense + BM25, filtered to the selected policy version
 → 5 Coverage rules          eligibility, coverage, exclusions, waiting period   (Python)
 → 6 Financial calculation   non-medical items, deductible, co-pay, limits        (Python, Decimal)
 → 7 Fraud check             review flags only, never an automatic rejection
 → 8 Interpretation          Gemini picks and orders the rule explanations
 → 9 Verification            citations, amounts, consistency → final decision
```

The model reads and explains. **Python decides and calculates.** See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run it

Needs Python 3.12, Node 22, MongoDB on `127.0.0.1:27017` and a Gemini API key.

```bash
python3 -m venv backend/venv
backend/venv/bin/pip install -r backend/requirements.txt
cp backend/.env.example backend/.env          # set CLAIMS_PROVIDER_API_KEY
backend/venv/bin/python -m backend.scripts.index_policies    # with the API stopped

backend/venv/bin/python -m uvicorn backend.app.main:app --port 8000
npm --prefix frontend install
npm --prefix frontend run dev                 # http://localhost:5173
```

Re-run the index command (API stopped) whenever files in `backend/knowledge_base/` change: the local Qdrant folder allows one
process. Swagger UI is at `http://127.0.0.1:8000/docs`.

**Free-tier limit:** Gemini allows 15 requests a minute and one claim uses several, so leave about 20 seconds between claims.
A rate-limit hit is shown as a processing failure, never as a claim decision.

**Try it:** on *New claim*, pick an entry under **Load sample case** (synthetic inputs from `evaluation/claims/`), check the
form, then adjudicate.

| Upload | Retrieval in a claim | Policy search |
|---|---|---|
| ![Upload](docs/screenshots/upload.png) | ![Retrieval](docs/screenshots/retrieval.png) | ![Search](docs/screenshots/policy-search.png) |

## API

| Method and path | Purpose |
|---|---|
| `POST /api/v1/claims/adjudicate` | Adjudicate and return the result (JSON, or multipart `claim` + `files`) |
| `POST /api/v1/claims` | Same input, runs in the background and saves progress (used by the UI) |
| `GET /api/v1/claims`, `GET/DELETE /api/v1/claims/{id}` | List, read, delete saved claims |
| `GET /api/v1/policies` | Policy catalog and clauses |
| `GET /api/v1/policies/{id}/{version}/search?q=` | Hybrid search over one policy version |
| `GET /api/v1/samples`, `GET /api/v1/samples/{case}/{file}` | Synthetic sample inputs (never expected results) |
| `GET /health` | Liveness |

`claim` is JSON with `claim_id`, `entities` (form fields), `documents` (`document_id`, `document_type`, `file_name`) and
`require_documents`. The response includes a `modules` list with the status, summary, details and citations of every step.

## Evaluation and tests

10 synthetic claims run against live Gemini on 12 December 2026: 10/10 decisions, 8/8 determinable amounts, 37/37 citations
valid, 5.5 s on average. The cases are few, self-authored and were used to fix defects, so read the
[report](docs/EVALUATION_REPORT.md) before quoting these numbers.

```bash
backend/venv/bin/python -m unittest discover -s backend/tests -q     # offline, models faked
npm --prefix frontend run lint && npm --prefix frontend test && npm --prefix frontend run build

backend/venv/bin/python evaluation/make_claims.py          # rebuild the sample inputs
backend/venv/bin/python -m evaluation.evaluate             # live; stop the API first
```

## Code map

| Path | Contents |
|---|---|
| `backend/app/pipeline/modules/` | One file per step above; start reading at `__init__.py` |
| `backend/app/services/` | Document reading, extraction, bill parser, retrieval, rules, verification, confidence |
| `backend/app/api/` | Claim, policy, sample and health routes |
| `backend/app/schemas/` | Pydantic contracts |
| `backend/knowledge_base/` | Policy wording, machine rules, historical examples |
| `frontend/src/` | Claims list, new claim, claim result and policy pages |
| `evaluation/` | Sample claims, expected outcomes, evaluation script and results |

Demo walkthrough: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Limits

- Payment decisions work only for the synthetic **DEMO-CARE 2026.1** policy. The public Medicare excerpt is searchable, but
  claims against it return Needs More Information.
- Non-medical items are matched by keyword. There is no room-rent sub-limit and no medical-necessity judgement.
- Bill line items are read only when an amount has two decimals or a currency in front of it.
- Uploads: TXT, PDF, PNG, JPEG; up to 5 MiB each, 12 pages per document and 30 per claim. Uploaded files are not
  kept after processing; the decision, with the facts extracted from them, is saved in MongoDB.
- No login or per-user access control. Do not expose it publicly or load real patient data.
- Not deployed; it runs locally.
