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

LangChain integrates Gemini for visual transcription. LangGraph will coordinate the adjudication pipeline when its stages exist. Python owns policy calculations.

## Run locally

Start the API from the project root with `backend/venv/bin/python -m uvicorn backend.app.main:app --reload`. Start Vite with `npm --prefix frontend run dev`.

## M03 local indexing

Run from the repository root using Python 3.12. Install dependencies with `python -m pip install -r backend/requirements.txt`. Copy `backend/.env.example` to `backend/.env` and set the server-side Gemini key for provider-backed runs.

```bash
python -m unittest discover -s backend/tests -v
python -m backend.scripts.index_policies
```

The indexing command sends manifest-listed clause and example text to Gemini. It writes named dense and BM25 sparse vectors into local Qdrant storage at `backend/.qdrant`. Repeat the command for the same corpus to upsert stable IDs. For a changed corpus or embedding model, build a fresh collection with `--collection claims_m03_v2` and use it after a successful run. The previous collection stays available. BM25 uses corpus document frequencies, mean document length, k1=1.2 and b=0.75. Query terms must use the same tokenizer and term indices with unit weights.

Claim extraction accepts a bounded stream (5 MiB), declared MIME type and filename. It reads native PDF text first and optionally calls Gemini for textless pages and JPEG/PNG images. Visual results carry an uncertainty flag. Page numbers start at 1. Extracted claim pages stay in request memory. The indexer reads only knowledge-base files.
