# Code tour

The one sentence to remember: **the model reads and explains; plain Python decides and calculates.**

## Every source file

### Backend: app and HTTP (`backend/app/`)
| File | What it does |
|---|---|
| `main.py` | Starts the app: database, policy search, models, routes, safe error messages |
| `core/config.py` | Settings from `CLAIMS_*` variables or `backend/.env` |
| `api/claims.py` | Adjudicate now, or save a claim and adjudicate in the background; list, read, delete |
| `api/uploads.py` | Reads the request and files within limits; turns failures into safe messages |
| `api/claim_store.py` | Saved claims in MongoDB and the background job that updates progress |
| `api/policies.py` | Policy catalog and policy search (read-only) |
| `api/samples.py` | Serves the sample claim inputs, never the expected answers |
| `api/rate_limit.py` | Per-IP limit on claim submissions for the public demo |
| `api/health.py` | `/health` for the hosting platform |

### Backend: pipeline (`backend/app/pipeline/`)
| File | What it does |
|---|---|
| `adjudication.py` | Connects the ten steps with LangGraph and runs them |
| `state.py` | What the steps share, and the swappable models (tests use fakes) |
| `modules/__init__.py` | The order of the ten steps |
| `modules/base.py` | Document labels and the per-step result builder |
| `modules/intake_check.py` … `verification.py` | One file per step, listed in the walkthrough below |

### Backend: services (`backend/app/services/`)
| File | What it does |
|---|---|
| `documents/reader.py` | TXT, PDF and images to page text; scans are read by the vision model |
| `documents/bill_parser.py` | Reads bill lines with a pattern, no model |
| `llm/model.py` | Creates the chat model (Gemini, or local Ollama) |
| `llm/extractor.py` | Pulls facts from documents; each fact must quote its source |
| `llm/clinical_review.py` | One model call: do the documents fit together? Which bill lines look non-medical? |
| `llm/explainer.py` | Model picks which rule explanations to show, and checks the answer |
| `llm/explainer_agent.py` | Same job as an agent that can look up rules, amounts and policy wording |
| `rag/embeddings.py` | Text to vectors with Gemini |
| `rag/indexer.py` | Loads policy clauses and past decisions into Qdrant |
| `rag/retriever.py` | Hybrid search: meaning (dense) plus keywords (BM25), merged by rank |
| `rag/exclusion_screen.py` | Model checks whether a retrieved exclusion clause fits the claim |
| `rules/facts.py` | Merges facts from form and documents; disagreements become questions |
| `rules/engine.py` | **Makes the decision and calculates the money** |
| `rules/verifier.py` | Rejects wrong citations or sums before the answer goes out |
| `rules/confidence.py` | The confidence score formula |

### Data shapes, script and knowledge base
| File | What it does |
|---|---|
| `schemas/__init__.py` | Claim input, the four decisions and the response |
| `schemas/claim.py`, `rules.py`, `decision.py` | Extracted facts, rule results, explanation and verification |
| `schemas/evidence.py`, `review.py`, `api.py` | Search hits, clinical review answer, policy catalog |
| `backend/scripts/index_policies.py` | Rebuilds the search index |
| `backend/knowledge_base/` | Policy wording, machine rules, past decisions (data, not code) |
| `backend/tests/` | Offline tests with fake models |

### Frontend (`frontend/src/`)
| File | What it does |
|---|---|
| `main.tsx`, `App.tsx` | Start React and choose the page |
| `pages/ClaimsListPage.tsx` | All saved claims |
| `pages/NewClaimPage.tsx` | Claim form, then document upload |
| `pages/ClaimDetailPage.tsx` | Result, amounts, citations and each step |
| `pages/PoliciesPage.tsx` | Policy clauses and a search box |
| `components/DocumentSlot.tsx` | One upload box with a View pop-up |
| `components/DecisionPanel.tsx`, `DecisionBadge.tsx` | Decision summary and coloured label |
| `components/CitationList.tsx`, `ModuleTable.tsx`, `Sidebar.tsx` | Citations, step table, menu |
| `services/api.ts` | All calls to the backend |
| `services/claimForm.ts` | Form fields, checks and request building |
| `services/format.ts`, `modules.ts` | Money and file checks; step descriptions |
| `services/pollClaim.ts`, `route.ts` | Refresh a running claim; `#/` page routing |
| `types/claims.ts` | TypeScript copies of the backend shapes |

`frontend/tests/` checks the form helpers and polling.

### Evaluation (`evaluation/`)
| File | What it does |
|---|---|
| `make_claims.py` | Writes the 12 synthetic claims |
| `evaluate.py` | Runs them through the real API and scores them |
| `evaluate_retrieval.py` | Compares dense, keyword and hybrid search |
| `expected_results.json`, `retrieval_cases.json` | Answers written by hand before running |
| `results.json`, `retrieval_results.json` | Output of the last runs |
| `claims/`, `demo_images/` | Sample inputs, including scanned images |

## Follow one claim through the code

Example: an inpatient bill of INR 32,800 with three scanned documents.

The request reaches `api/claims.py`, `api/uploads.py` reads the files, and `pipeline/adjudication.py` runs:

| # | Step (file in `pipeline/modules/`) | What happens to this claim |
|---|---|---|
| 1 | `intake_check.py` | Final bill, discharge summary and pre-auth are all attached |
| 2 | `digitisation.py` | The vision model reads the scans; the values are marked uncertain |
| 3 | `extraction.py` | Facts are pulled out and matched with the form; bill lines are read |
| 4 | `clinical_review.py` | The model checks the documents make medical sense; problems only raise a flag |
| 5 | `policy_rag.py` | Finds relevant clauses; screens any specific exclusion against the claim |
| 6 | `coverage_rules.py` | Python checks membership, coverage, exclusions, waiting period (and calculates) |
| 7 | `financials.py` | Shows: 32,800 − 1,300 non-medical − 1,000 deductible − 3,050 co-pay = 27,450 |
| 8 | `fraud_check.py` | Collects warning signals for a person |
| 9 | `interpretation.py` | The agent chooses which rules and clauses explain the result |
| 10 | `verification.py` | Re-checks citations and sums; a failure becomes Needs More Information |

The rules run inside step 6 (`services/rules/engine.py`); step 7 only displays the calculation.

## Likely interview questions

**1. Does the AI decide the claim?**
No. Python rules decide and calculate every amount. The model reads documents, reviews consistency, screens exclusions and explains.

**2. Then is this just a rule engine?**
The rules cannot read a scanned bill or notice that "root canal" is dental treatment. The model does that; its findings become facts or questions.

**3. What is RAG doing here?**
It retrieves evidence and past decisions, and finds exclusion clauses whose wording differs from the claim. If the model thinks one may apply, the claim goes to a reviewer. It never rejects on that alone.

**4. Why hybrid search, and is it better?**
On my 16 reworded queries, recall@3 was: dense 1.00, hybrid 0.81, BM25 0.69. So hybrid was **worse** than dense alone here, because weak keyword matches pull the ranking down. It is a small test on a small policy; keywords may help with codes and exact terms, but I have not measured that.

**5. How do you stop hallucinations?**
Extracted facts and review findings must quote the document word for word, answers are checked against a schema, and `verifier.py` compares citations and amounts with the policy and rules.

**6. What about prompt injection in a document?**
Document text is treated as data. The model has no way to set the decision or an amount, and one test case contains an injected instruction.

**7. Can I add a new policy?**
Text alone makes it searchable, but claims return Needs More Information. Its rules file has to be written and checked by hand.

**8. What does the confidence score mean?**
A weighted formula over completeness, consistency, certainty and policy support. It is not a probability.

**9. How accurate is it?**
I test on a small set of synthetic claims I wrote myself, and I fixed bugs after seeing them. That shows the paths work, not how accurate it would be on real claims. See `docs/EVALUATION_REPORT.md`.

**10. Is it production ready?**
No. There is no login, the rate limit is per process, the data is synthetic only, the free Gemini tier allows about one claim a minute, and the fraud check is basic.
