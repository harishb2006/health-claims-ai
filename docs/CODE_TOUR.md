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
| `api/rate_limit.py` | Limits claim submissions per user, per IP and in total |
| `api/health.py` | `/health` for the hosting platform |

### Backend: pipeline (`backend/app/pipeline/`)
| File | What it does |
|---|---|
| `adjudication.py` | Connects the nine steps with LangGraph and runs them |
| `state.py` | What the steps share, and the swappable models (tests use fakes) |
| `modules/__init__.py` | The order of the nine steps |
| `modules/base.py` | Document labels and the per-step result builder |
| `modules/intake_check.py` | Step 1: are the needed documents attached? |
| `modules/digitisation.py` | Step 2: turns files into page text |
| `modules/extraction.py` | Step 3: facts and bill lines |
| `modules/policy_rag.py` | Step 4: the Policy Agent |
| `modules/coverage_rules.py` | Step 5: runs the Python rules |
| `modules/financials.py` | Step 6: shows the calculation |
| `modules/fraud_check.py` | Step 7: the Fraud Agent |
| `modules/interpretation.py` | Step 8: the Decision Review Agent |
| `modules/verification.py` | Step 9: final checks, then the response |

### Backend: services (`backend/app/services/`)
| File | What it does |
|---|---|
| `documents/reader.py` | TXT, PDF and images to page text; scans are read by the vision model |
| `documents/bill_parser.py` | Reads bill lines with a pattern, no model |
| `llm/model.py` | Creates the Gemini chat model |
| `llm/extractor.py` | Pulls facts from documents; each fact must quote its source |
| `llm/clinical_review.py` | The Fraud Agent's model call: do the documents fit together? Which bill lines look non-medical? |
| `llm/decision_review.py` | The Decision Review Agent's model call: choose explanations and list quoted concerns |
| `llm/explanation.py` | The agents' "what I did" text; hidden if it states a number the claim and policy never did |
| `llm/explainer.py` | Plain explanation selector, and the checks on any explanation |
| `rag/embeddings.py` | Text to vectors with Gemini |
| `rag/indexer.py` | Loads policy clauses and past decisions into Qdrant |
| `rag/retriever.py` | Hybrid search: meaning (dense) plus keywords (BM25), merged by rank |
| `rag/policy_agent.py` | The Policy Agent: may call `search_policy` again, then judges exclusion clauses |
| `rag/exclusion_screen.py` | Checks exclusion verdicts; also the one-call fallback |
| `rules/facts.py` | Merges facts from form and documents; disagreements become questions |
| `rules/engine.py` | **Makes the decision and calculates the money** |
| `rules/verifier.py` | Rejects wrong citations or sums before the answer goes out |
| `rules/confidence.py` | The confidence score formula |

### Data shapes, script, knowledge base and tests
| File | What it does |
|---|---|
| `backend/app/schemas/__init__.py` | Claim input, the four decisions and the response |
| `backend/app/schemas/claim.py` | Extracted facts and the intake result |
| `backend/app/schemas/rules.py` | Rule results |
| `backend/app/schemas/decision.py` | Explanation draft and verification result |
| `backend/app/schemas/evidence.py` | Search hits and exclusion verdicts |
| `backend/app/schemas/review.py` | Answers from the two review model calls |
| `backend/app/schemas/api.py` | Policy catalog shapes |
| `backend/scripts/index_policies.py` | Rebuilds the search index |
| `backend/knowledge_base/manifest.json` | Lists the policy files |
| `backend/knowledge_base/synthetic_policies/demo-care.json` | Policy wording |
| `backend/knowledge_base/structured_rules/demo-care.json` | The same policy as machine rules |
| `backend/knowledge_base/historical_examples/demo-care.json` | Past decisions (advisory only) |
| `backend/requirements.txt` | Python dependencies |
| `backend/.env.example` | Settings template, no secrets |
| `backend/tests/test_adjudicator.py` | Explanation selection checks |
| `backend/tests/test_ai_steps.py` | The three agents, with fake models |
| `backend/tests/test_api.py` | HTTP endpoints |
| `backend/tests/test_decisions.py` | The four outcomes end to end |
| `backend/tests/test_deploy.py` | Rate limits and hosting settings |
| `backend/tests/test_document_workflow.py` | Uploads through to a decision |
| `backend/tests/test_exclusions.py` | Exclusion screening |
| `backend/tests/test_extraction.py` | Fact extraction |
| `backend/tests/test_foundation.py` | Schemas and config |
| `backend/tests/test_history.py` | Saved claims |
| `backend/tests/test_ingestion.py` | Reading documents and building the search index |
| `backend/tests/test_normalize.py` | Date and amount formats |
| `backend/tests/test_policies.py` | Policy endpoints |
| `backend/tests/test_retrieval.py` | Search and fusion |
| `backend/tests/test_rules.py` | Rule engine and money |
| `backend/tests/test_samples.py` | Sample endpoint |
| `backend/tests/test_verifier.py` | Citation and sum checks |

### Frontend (`frontend/`)
| File | What it does |
|---|---|
| `src/main.tsx` | Starts React |
| `src/App.tsx` | Chooses the page |
| `src/pages/ClaimsListPage.tsx` | All saved claims |
| `src/pages/NewClaimPage.tsx` | Claim form, then document upload |
| `src/pages/ClaimDetailPage.tsx` | Result, amounts, citations and each step |
| `src/pages/PoliciesPage.tsx` | Policy clauses and a search box |
| `src/pages/workspace.css` | Page styles |
| `src/App.css` | Layout styles |
| `src/index.css` | Base styles |
| `src/components/DocumentSlot.tsx` | One upload box with a View pop-up |
| `src/components/DecisionPanel.tsx` | Decision summary |
| `src/components/DecisionBadge.tsx` | Coloured decision label |
| `src/components/CitationList.tsx` | Policy citations |
| `src/components/ModuleTable.tsx` | Step table |
| `src/components/AiExplanations.tsx` | What each AI agent says it did |
| `src/components/Sidebar.tsx` | Menu |
| `src/services/api.ts` | All calls to the backend |
| `src/services/claimForm.ts` | Form fields, checks and request building |
| `src/services/format.ts` | Money and file checks |
| `src/services/modules.ts` | Step descriptions |
| `src/services/pollClaim.ts` | Refreshes a running claim |
| `src/services/route.ts` | `#/` page routing |
| `src/types/claims.ts` | TypeScript copies of the backend shapes |
| `src/assets/hero.png` | Image asset |
| `src/assets/react.svg` | Image asset |
| `src/assets/vite.svg` | Image asset |
| `tests/format.test.ts` | Tests the form helpers |
| `tests/pollClaim.test.ts` | Tests polling |
| `index.html` | The page React mounts into |
| `package.json` | Dependencies and scripts |
| `package-lock.json` | Locked versions |
| `vite.config.ts` | Build and dev server settings |
| `tsconfig.json` | TypeScript settings |
| `tsconfig.app.json` | TypeScript settings for the app |
| `tsconfig.node.json` | TypeScript settings for tooling |
| `.oxlintrc.json` | Lint rules |
| `.env.example` | Backend address template |
| `.gitignore` | Files git skips |
| `vercel.json` | Vercel hosting settings |

### Evaluation, deployment and docs
| File | What it does |
|---|---|
| `evaluation/__init__.py` | Makes the folder importable |
| `evaluation/make_claims.py` | Writes the 12 synthetic claims |
| `evaluation/evaluate.py` | Runs them through the real API and scores them |
| `evaluation/evaluate_retrieval.py` | Compares dense, keyword and hybrid search |
| `evaluation/expected_results.json` | Expected answers, written by hand |
| `evaluation/retrieval_cases.json` | Search test queries |
| `evaluation/results.json` | Output of the last claim run |
| `evaluation/retrieval_results.json` | Output of the last search run |
| `evaluation/claims/` | Sample claim inputs |
| `evaluation/demo_images/` | Sample scanned images |
| `render.yaml` | Render hosting (Python runtime, no Docker) |
| `.gitignore` | Files git skips |
| `README.md` | Start here |
| `docs/ARCHITECTURE.md` | How it fits together |
| `docs/architecture.png` | Pipeline picture |
| `docs/CODE_TOUR.md` | This file |
| `docs/DEMO_SCRIPT.md` | What to show in the demo |
| `docs/DEPLOY.md` | Hosting steps |
| `docs/EVALUATION_REPORT.md` | Measured results |
| `docs/screenshots/` | Four screenshots of the app |

## Follow one claim through the code

Example: an inpatient bill of INR 32,800 with three scanned documents.

The request passes `api/rate_limit.py`, reaches `api/claims.py`, `api/uploads.py` reads the files, and `pipeline/adjudication.py` runs:

| # | Step (file in `pipeline/modules/`) | What happens to this claim |
|---|---|---|
| 1 | `intake_check.py` | Final bill, discharge summary and pre-auth are all attached |
| 2 | `digitisation.py` | The vision model reads the scans; the values are marked uncertain |
| 3 | `extraction.py` | Facts are pulled out and matched with the form; bill lines are read |
| 4 | `policy_rag.py` (Policy Agent) | Searches the policy, may search again, judges exclusion clauses |
| 5 | `coverage_rules.py` | Python checks membership, coverage, exclusions, waiting period and calculates |
| 6 | `financials.py` | Shows: 32,800 − 1,300 non-medical − 1,000 deductible − 3,050 co-pay = 27,450 |
| 7 | `fraud_check.py` (Fraud Agent) | Rule checks plus one model call; warnings for a person |
| 8 | `interpretation.py` (Decision Review Agent) | Explains the result and lists quoted audit concerns |
| 9 | `verification.py` | Re-checks citations and sums; a failure becomes Needs More Information |

The rules run inside step 5 (`services/rules/engine.py`); step 6 only displays the calculation.

`CLAIMS_AGENT_MODE=full` (default) lets the Policy Agent search and judge. `light` uses one direct exclusion check instead, to save model calls.

## Limits on submissions

Per browser id: 5 claims in 10 minutes and 20 a day. Per IP: 10 a minute. Everyone together: 20 a minute. A browser id can be cleared, so the other two caps still apply. Counts are in memory, for one server.

## Likely interview questions

**1. Does the AI decide the claim?**
No. Python rules decide and calculate every amount. The models read documents, look for exclusions and fraud signs, and explain.

**2. What makes it agentic?**
The Policy Agent has a tool, `search_policy`. It sees a first search, chooses whether to search again in its own words (at most twice), then submits verdicts. The Fraud Agent and Decision Review Agent are single model calls with one narrow job each, not tool loops. The order of the nine steps is fixed; the models do not plan it.

**3. Why can't the AI change the money?**
No model output has a field for the decision or an amount that the code reads. Agents can add evidence, flags and explanations; `engine.py` calculates and `verifier.py` re-checks. An exclusion an agent suspects becomes a question for a reviewer, never a rejection. A non-medical label from the Fraud Agent does not change the sum.

**4. Then is this just a rule engine?**
The rules cannot read a scanned bill or notice that "root canal" is dental treatment. The model does that; its findings become facts or questions.

**5. What is RAG doing here?**
It retrieves policy clauses and similar past decisions, and finds exclusion clauses whose wording differs from the claim.

**6. Why is hybrid search worse than dense on your test (0.81 vs 1.00)?**
On my 16 reworded queries, recall@3 was dense 1.00, hybrid 0.81, BM25 0.69. The queries avoid the policy's words, so keyword search matches weakly or wrongly, and rank fusion gives those matches weight that pushes the right clause down. It is a small test on a small policy. Keywords may help with codes and exact terms, but I have not measured that. Mandatory rules do not depend on search.

**7. How do you stop hallucinations?**
Extracted facts and agent findings must quote the claim text or are dropped, answers are checked against a schema, and `verifier.py` compares citations and amounts with the policy and rules.

**8. What about prompt injection in a document?**
Document text is treated as data, the model cannot set the decision or an amount, and one test claim contains an injected instruction.

**9. What does the confidence score mean?**
A weighted formula over completeness, consistency, certainty and policy support. The audit can only lower it (0.10 per concern, at most three). It is not a probability.

**10. What if a model call fails?**
The Policy Agent falls back to one direct call, the Decision Review Agent to the plain selector, and a failed Fraud Agent or exclusion check is flagged for a person.

**11. How accurate is it?**
I test on a small set of synthetic claims I wrote myself, and I fixed bugs after seeing them. That shows the paths work, not how accurate it would be on real claims. See `docs/EVALUATION_REPORT.md`.

**12. Is it production ready?**
No. There is no login, the limits are per process, the data is synthetic only, the free Gemini tier is small, and the fraud check is basic.
