# Claims AI — GenAI healthcare claims adjudication

An operator fills a claim form, uploads the **pre-authorisation**, **final itemised bill** and **doctor notes**, and gets one of
**Approve / Partially Approve / Reject / Needs More Information** with the amount breakdown, reasoning, cited policy clauses,
a confidence score and review flags. All data is synthetic. This is a demonstration, not a production insurer.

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
 → 8 Interpretation          Gemini selects which rules explain the result
 → 9 Verification            citations, amounts, consistency → final decision
```

The model reads and explains. **Python decides and calculates.** See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run it

Needs Python 3.12, Node 22, MongoDB on `127.0.0.1:27017` and a Gemini API key.

```bash
python3 -m venv backend/venv
backend/venv/bin/pip install -r backend/requirements.txt
cp backend/.env.example backend/.env          # set CLAIMS_PROVIDER_API_KEY
backend/venv/bin/python -m backend.scripts.index_policies

backend/venv/bin/python -m uvicorn backend.app.main:app --port 8000
npm --prefix frontend install
npm --prefix frontend run dev                 # http://localhost:5173
```

Swagger UI is at `http://127.0.0.1:8000/docs`.

**Free-tier limit:** Gemini allows 15 requests a minute on the free tier and one claim uses several, so leave about 20 seconds
between claims. A rate-limit hit is shown as a processing failure, never as a claim decision.

**Offline alternative:** set `CLAIMS_CHAT_PROVIDER=ollama` for local extraction and explanation. Policy search still uses
Gemini embeddings. The Ollama path was not re-evaluated after the current changes.

## API

| Method and path | Purpose |
|---|---|
| `POST /api/v1/claims/adjudicate` | Adjudicate and return the result (JSON, or multipart `claim` + `files`) |
| `POST /api/v1/claims` | Same input, runs in the background and saves progress (used by the UI) |
| `GET /api/v1/claims`, `GET/DELETE /api/v1/claims/{id}` | List, read, delete saved claims |
| `GET /api/v1/policies` | Policy catalog and clauses |
| `GET /health` | Liveness |

`claim` is JSON with `claim_id`, `entities` (form fields), `documents` (`document_id`, `document_type`, `file_name`) and
`require_documents`. Each response includes a `modules` list: the status, summary, details and citations of every step.

## Evaluation

10 synthetic claim bundles, run against live Gemini on 12 December 2026: 10/10 decisions, 8/8 determinable amounts,
33/33 citations valid, about 5 s per claim. Small sample, and two defects found in an earlier run were fixed before this
one, so read the [report](docs/EVALUATION_REPORT.md) before quoting the numbers.

```bash
backend/venv/bin/python evaluation/make_claims.py          # rebuild the bundles
backend/venv/bin/python -m evaluation.evaluate_bundles     # stop the API first: local Qdrant allows one process
```

## Tests

```bash
backend/venv/bin/python -m unittest discover -s backend/tests -q     # offline, models faked
npm --prefix frontend run lint && npm --prefix frontend test && npm --prefix frontend run build
```

## Code map

| Folder | Contents |
|---|---|
| `backend/app/pipeline/modules/` | One file per step above; start reading at `__init__.py` |
| `backend/app/services/` | Document reading, extraction, bill parser, retrieval, rules, verification, confidence |
| `backend/app/schemas/` | Pydantic contracts |
| `backend/knowledge_base/` | Synthetic policy, public policy excerpt, rules, historical examples |
| `frontend/src/` | Claims list, new claim, claim result and policy pages |
| `evaluation/` | Claim bundles, expected outcomes, evaluation script and results |

## Limits

- Payment decisions work for the synthetic **DEMO-CARE 2026.1** policy. The public Medicare excerpt and uploaded policies are
  searchable, but claims against them return Needs More Information.
- Non-medical items are matched by keyword. There is no room-rent sub-limit and no medical-necessity judgement.
- Line items are read only when an amount has two decimals or a currency in front of it.
- Uploads: TXT, PDF, PNG, JPEG, up to 5 MiB each and 12 pages. Documents are processed in memory and not stored.
- No login or per-user access control. Do not expose it publicly or load real patient data.
