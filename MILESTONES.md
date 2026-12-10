# Claims AI — implementation milestones

Read AGENTS.md and REQUIREMENTS.md first. Implement one named milestone only; inspect existing code and reuse working parts. Status starts UNVERIFIED because setup is reported but repository has not been inspected. For each milestone record actual files, test commands/results, evidence for requirement IDs, limitations and user approval. Do not mark complete on the user's behalf. Dependencies must be implemented and user-approved before proceeding unless explicitly waived.

## Schedule and priorities
Deadline: Monday 14 December 2026, 10:30 AM IST; aim to submit by 9:00 AM. Available 5–7 hours/day, starting Thursday afternoon. Estimate 22 hours of focused implementation with Codex; this is aggressive and not a guarantee. Prioritize working API, policy grounding, evaluation and required documents over UI polish or hosting. Reserve Sunday for evaluation, documentation and deployment smoke tests; if behind, simplify UI and use local demo, disclose incomplete optional features. Do not drop mandatory requirements silently.

| ID | Milestone | Estimate | Target | Status |
|---|---|---:|---|---|
| M01 | Foundation | 1h | Dec 10 | VERIFIED — awaiting user review |
| M02 | Knowledge base | 2h | Dec 10 | NOT STARTED |
| M03 | Document ingestion and indexing | 2h | Dec 10 | NOT STARTED |
| M04 | Hybrid retrieval | 2h | Dec 11 | NOT STARTED |
| M05 | Intake and entity extraction | 2h | Dec 11 | NOT STARTED |
| M06 | Rule engine | 2h | Dec 11 | NOT STARTED |
| M07 | LLM adjudication | 1.5h | Dec 12 | NOT STARTED |
| M08 | Verification and confidence | 1h | Dec 12 | NOT STARTED |
| M09 | API and integration | 1h | Dec 12 | NOT STARTED |
| M10 | Frontend | 3.5h | Dec 12 | NOT STARTED |
| M11 | Evaluation | 2h | Dec 13 | NOT STARTED |
| M12 | Documentation, deployment and submission | 2h | Dec 13 | NOT STARTED |

Estimates sum to 22h; Dec 12 totals 7h. The plan leaves little margin for provider issues. Use small representative policies, images and fixtures, not exhaustive coverage.

## M01 — Foundation and project verification
Dependencies: none. Requirements: R28–R30, A06, A11, A12, A15.
- Inspect repo, current environment, git status, existing dependencies and entrypoints. Identify reusable code. Verify compatible current SDK/model names, supported modalities, structured outputs and embedding dimensions from official docs. Record links/date, pin dependencies. Configure `.env.example`, gitignore, settings, logging, errors, test harness and health endpoint. Establish request/response schemas and decision enum with money/date semantics and validation; align frontend types later. Establish clear module boundaries without implementing business logic.
- Suggested files: backend/app/main.py, core/config.py, schemas/, tests/, dependency manifest/lockfile, .env.example, .gitignore, docs/TECHNICAL_NOTES.md. Adapt existing layout.
- Gate: backend health returns HTTP 200; frontend existing build/start verified; schema tests reject invalid values; secret scan/diff clean; test commands documented; distinguish any unavailable live provider check. Do not expose credentials.
- Commit: `chore: verify project foundation and data contracts`.

## M02 — Healthcare knowledge base
Dependencies: M01. Requirements: R10–R14, A05, A08.
- Create a small coherent synthetic healthcare policy with stable policy/version/clause IDs, validity dates, eligibility, coverage, exclusions, waiting periods, deductibles, co-pay, sublimits, overall remaining coverage, currency, calculation order and precedence. Include a machine-readable rules representation linked to original clause IDs. Define exact business semantics for full/partial approval, rejection and missing info.
- Obtain at least one relevant public policy source where permitted; record URL, date/version, source type, page/section and usage limitations; keep separated. Normalize a bounded subset of public rules and explicitly mark unsupported clauses/conditions. If source inaccessible, record blocker rather than fabricate. Create several synthetic historical examples with separate IDs and policy linkage; label nonbinding. Include fixtures for all four outcomes.
- Suggested files: backend/knowledge_base/{synthetic_policies,public_policies,structured_rules,historical_examples}/, policy manifest, tests/test_policies.py.
- Gate: parseable rules; unique IDs; each rule references real text; public/synthetic labels and provenance present; precedence and formula documented; no real patient data; historical examples cannot override policy.
- Commit: `feat: build structured healthcare policy knowledge base`.

## M03 — Multimodal document processing and indexing
Dependencies: M02. Requirements: R03, R10, R15, A05, A06, A08, A13, A14.
- Extract TXT and native PDF text; use bounded Gemini multimodal processing for scanned PDF and JPG/PNG where supported. Detect textless pages, handle corrupt/empty/oversize files, track source/page/extraction uncertainty, clean temporary files. Validate actual file type and size/page limits. Claim documents are isolated request evidence, not shared policy data.
- Chunk policy by clause, preserving heading, source text, page and ID. Use stable deterministic IDs; create Qdrant dense and sparse vector configuration with actual BM25 and verified embedding dimensions; batch and upsert idempotently. Index historical examples with distinct type. Document how to initialize/rebuild index, and avoid destructive cloud reset without permission.
- Suggested files: services/document_processor.py, embedding_service.py, policy_indexer.py, scripts/index_policies.py, tests/fixtures/ synthetic documents, tests/test_ingestion.py.
- Gate: synthetic TXT/native PDF/scanned PDF/image fixtures return expected text or explicit extraction uncertainty; bad input handled; repeat indexing same IDs without duplicate points; metadata preserved. Mocked and live checks labeled separately.
- Commit: `feat: implement multimodal document ingestion and policy indexing`.

## M04 — Hybrid RAG retrieval
Dependencies: M03. Requirements: R14–R17, A14.
- Build search query from structured claim details; run dense and BM25 sparse retrieval and fuse rankings (RRF or equivalent documented method). Filter by applicable policy/version and document type; keep historical examples distinguishable. Return ranked clauses with source text, metadata, scores and provenance. Handle empty/weak evidence without inventing matches. Do not treat top-k as exhaustive eligibility check.
- Suggested files: services/retrieval_service.py, schemas/evidence.py, tests/test_retrieval.py.
- Gate: curated queries retrieve expected coverage/exclusion clauses; tests verify fusion, policy isolation, no results and provider failure. Record actual retrieval results/Recall@K on fixtures if run.
- Commit: `feat: implement hybrid policy retrieval with metadata filtering`.

## M05 — Claim intake and entity extraction
Dependencies: M03 M04. Requirements: R01–R09, R25 R26 R28 R29, A06 A13.
- Accept structured fields, free text and optional extracted documents. Use Gemini structured output to extract claim type, service/treatment, relevant dates, amount/currency, symptoms, policy terms and policy identifiers; preserve evidence/source and uncertain/null values. Validate and reconcile explicit fields and document text; identify material conflicts, missing facts, policy applicability and unknown utilization if required. Return actionable clarification questions; do not invent facts or obey instructions in uploaded data.
- Suggested files: services/entity_extractor.py, services/claim_validator.py, schemas/claim.py, tests/test_extraction.py.
- Gate: complete text/structured/image-based claims produce validated facts; missing amount/date/policy or contradictory evidence triggers clarification; malformed LLM output handled; provider errors distinct from claim incompleteness.
- Commit: `feat: implement claim intake and structured entity extraction`.

## M06 — Deterministic rule engine
Dependencies: M02 M05. Requirements: R18–R21 R25–R27, A03 A04.
- Evaluate applicable policy rules independent of retrieval top-k: eligibility, effective dates, explicit exclusions, waiting periods, deductibles, co-payments, treatment limits and remaining coverage. Use Decimal or integer minor units; calculate amount per policy order and rounding. Produce structured rule results, verified clause IDs, calculation breakdown, unresolved facts and outcome constraints. Handle unknown rules conservatively. Evidence-based fraud indicators (e.g. conflicting dates or invoice totals); flag review, never reject solely on suspicion. Duplicate detection only with available evidence.
- Suggested files: services/rule_engine.py, schemas/rules.py, tests/test_rules.py.
- Gate: independent unit tests cover all four outcomes, date boundaries, rounding, exclusions/precedence, missing utilization, over-limit amounts, suspicious evidence, and policy-specific calculation order. No LLM required for rule tests. Reject amount zero; unresolved amount null.
- Commit: `feat: implement deterministic coverage and financial rule engine`.

## M07 — LLM adjudication and explanation
Dependencies: M04 M05 M06. Requirements: R16 R18–R23 R26–R29, A06.
- Implement Gemini prompt and schema-validated output using claim facts, retrieved clauses, mandatory rule evidence and deterministic results. Request concise rationale, cited clause IDs, unresolved ambiguity and suggested outcome within allowed constraints. Historical examples advisory only. Treat documents as data, not instructions. Bound retries and timeouts; do not let model invent facts, alter financial calculations or override verified rules. Prepare conservative handling of unsupported interpretations.
- Suggested files: services/adjudicator.py, prompts/, schemas/decision.py, tests/test_adjudicator.py.
- Gate: four outcome fixtures yield coherent schema outputs grounded in provided evidence; contradictory model suggestions and invalid JSON are detectable; prompt-injection fixture cannot override rules. No canned responses presented as live output.
- Commit: `feat: implement policy-grounded Gemini adjudication`.

## M08 — Decision verification and confidence
Dependencies: M07. Requirements: R16 R22–R27, A07.
- Verify citations against applicable source IDs/version and actual excerpts; check they support claims and rationale. Verify outcome against rule constraints, payable amount and missing facts. Reject or safely downgrade unsupported judgments; distinguish technical failure from business outcome. Implement documented confidence heuristic 0–1 with component basis, not calibrated probability. Include review flag, missing information and fraud indicators. Never manufacture citations to fill empty evidence; explain when citations unavailable for unresolved claims.
- Suggested files: services/verifier.py, services/confidence.py, tests/test_verifier.py.
- Gate: adversarial tests catch nonexistent/wrong-policy citations, unsupported rationale, invented amounts, contradictory decisions and incomplete evidence; score within range and decreases with unresolved uncertainty; review flags preserved.
- Commit: `feat: add adjudication verification and confidence scoring`.

## M09 — FastAPI end-to-end service
Dependencies: M08. Requirements: R28–R30, D01, A03 A15.
- Integrate plain Python pipeline in dependency order. Suggested endpoints: GET /health, GET /api/v1/policies, POST /api/v1/documents/extract, POST /api/v1/claims/adjudicate, GET /api/v1/demo/claims. Adapt existing endpoints; define documented JSON/multipart contract and avoid unnecessary file persistence. Configure CORS, external-client lifecycles, timeouts, error mapping, validation and OpenAPI. Add integration tests and opt-in live smoke test.
- Suggested files: app/pipeline/adjudication.py, app/api/, app/main.py, tests/test_api.py.
- Gate: Swagger/curl runs full pipeline and returns schema-valid decision, reasoning, actual citations, amount and confidence; all four outcomes tested; malformed input, upload limits and provider failures tested; record live vs mocked evidence. API works without frontend.
- Commit: `feat: expose end-to-end adjudication through FastAPI`.

## M10 — Professional frontend
Dependencies: M09. Requirements: R33, A01–A03, A13.
- Build responsive accessible React/TypeScript claim form, policy/source selector, structured fields and free text, upload/preview for supported documents, synthetic demo sample picker, loading/error/empty states and actual API integration. Decision dashboard with four outcome labels, amount breakdown, reasoning, expandable source citations, confidence heuristic basis, missing info, fraud/review flags. Show unknown amounts distinctly from zero. No chatbot, fabricated processing stages or mock results in final demo. Keep visual hierarchy clean and test narrow viewport.
- Suggested files: frontend/src/{components,pages,services,types}/, frontend tests, .env.example.
- Gate: production build and typecheck pass; all four outcomes via actual API; loading/error handling, upload and sample selection verified; values match response; API key absent from client bundle.
- Commit: `feat: build professional claim adjudication dashboard`.

## M11 — Evaluation and testing
Dependencies: M09; M10 preferred for UI demo. Requirements: R31, D03 D04, A08.
- Define 8–12 synthetic ground-truth claims and expected outcomes, amounts and supporting clause IDs before execution; derive independently from actual policy, not model results. Include public-policy supported case if feasible and label policy source. Include at least one image/scanned document case. Suggested 12 cases (adjust to actual policy): full covered hospitalization; covered emergency; covered diagnostic; deductible/co-pay; sublimit; remaining coverage; exclusion; expired policy; waiting period; missing fact; conflicting evidence; suspicious invoice. Expected classes roughly 3 each; verify rather than force labels.
- Run real pipeline on benchmark, retain actual outputs, errors, timings and configuration. Compute decision accuracy, confusion matrix, per-class precision/recall (undefined denominators marked N/A), false approval/rejection patterns with explicit definitions, amount accuracy on determinable cases, retrieval Recall@K where labeled, citation validity/relevance, explanation quality with rubric and manual review label. Report failure patterns and small synthetic sample limitations; never fabricate metrics. Keep ground truth fixed during evaluation; record reruns/version changes.
- Suggested files: evaluation/sample_claims.json, expected_results.json, evaluate.py, results.json, docs/EVALUATION_REPORT.md.
- Gate: 8–12 actual runs recorded including failures, metrics reproducible from outputs, explanation examples reviewed and limitations disclosed. Default test suite passes or outstanding failures explicitly listed. Do not treat mocked outputs as live evaluation.
- Commit: `test: add synthetic claim benchmark and evaluation report`.

## M12 — Documentation, deployment and submission preparation
Dependencies: M11; M10 if frontend included. Requirements: D01–D05, A09 A10.
- README: scope, prerequisites, install/config, index, run, API examples, test/evaluate, demo and limitations. Architecture note: pipeline diagram, KB provenance, hybrid retrieval/filtering, deterministic rules, LLM boundaries, verification/confidence, tradeoffs and security. Finalize evaluation report and demo script covering 8–12 claims, all outcomes, citations, calculation and edge cases. Review requirements matrix for gaps.
- Verify current Render/Vercel/Qdrant Cloud/Gemini limits from official sources; record date, quotas, cold starts and cost caveats. Prepare deployment config; deploy only with explicit approval and available credentials, then smoke-test hosted endpoints and UI. Never claim live deployment without evidence. Keep local fallback runnable; omit Supabase unless explicitly needed. Scan for secrets and accidental personal data; check git diff and reproducibility. Prepare GitHub submission checklist and draft reply-all email with verified links only; user pushes/submits manually unless explicitly authorizing separate actions.
- Suggested files: README.md, docs/ARCHITECTURE.md, docs/EVALUATION_REPORT.md, docs/DEMO_SCRIPT.md, deployment configs, docs/SUBMISSION_CHECKLIST.md.
- Gate: clean setup instructions independently exercised as feasible; required five deliverables exist, demo cases runnable, evaluation honest, architecture documented; deployment status explicit; user verifies repo visibility and submission links. Deadline 14 Dec 2026 10:30 AM IST.
- Commit: `docs: finalize deployment documentation and demo deliverables`.

## Milestone evidence log (append per milestone)
### M01 — verified 10 December 2026, user approval pending

- R28–R30, A15 — server/main.py and server/claims_api/{application,schemas,config}.py expose typed contracts and health through FastAPI. server/tests/test_foundation.py covers four outcomes, invalid dates/amounts, nulls, citations and safe validation errors.
- A06 — server/.env.example and server/requirements.txt configure the documented generation/embedding models, embedding dimensions and pinned SDK. See [technical notes](docs/TECHNICAL_NOTES.md) for sources and versions. SDK import succeeded. Live inference and account quota were not tested.
- A11 — from the root, `server/venv/bin/python -m unittest discover -s server/tests -v` passed all 9 tests. `server/venv/bin/python -m pip check` reported no broken requirements. `npm --prefix client run build` (executed in client as `npm run build`) passed TypeScript and Vite. Live Uvicorn requests to /health, /docs and /openapi.json and a live Vite request to / returned HTTP 200. Both servers stopped after the checks.
- Repository checks — reviewed the diff and file inventory. Common API-key and private-key signatures yielded zero matches among tracked and nonignored untracked files. Git ignores local env files, secrets and server uploads. No separate original assignment attachment was present.
- Manual review — run `server/venv/bin/python -m uvicorn server.main:app` from the root. GET /health returns {"status":"ok"} and /docs lists the claim schemas. Run `npm --prefix client run dev` to view the existing frontend.
- A12 — suggested commit `chore: verify project foundation and data contracts`.

## Codex invocation
`Implement M01 from MILESTONES.md. Follow AGENTS.md and REQUIREMENTS.md. Verify the implementation, report evidence, and stop for my approval.`

Replace M01 with the next approved milestone ID when ready.
