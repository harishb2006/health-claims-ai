# Architecture note

## Flow

![End-to-end workflow](architecture.png)

```
React UI ──form + files──► FastAPI ──► LangGraph (9 steps in a straight line) ──► verified JSON
                              │              │                │
                           MongoDB        Gemini           Qdrant (dense + BM25)
                     (claims, progress)  (read, agents)    (clauses, past decisions)
                                             ▲
                        knowledge_base/: policy wording + machine rules + historical examples
```

Each node is one file in `backend/app/pipeline/modules/` and returns a `ModuleResult`, so the code, the API response and the
claim screen use the same nine names. `pipeline/adjudication.py` only wires them in order. The work itself is in `services/`.

## Knowledge base

| Part | Folder | Used for |
|---|---|---|
| Policy wording | `synthetic_policies/` | Indexed clause by clause; retrieval and citation text |
| Machine rules | `structured_rules/` | The only source of decisions and amounts |
| Historical examples (8) | `historical_examples/` | Advisory context shown next to retrieved clauses; never binding, never cited |

`manifest.json` lists the policies. A policy can decide claims only if its rules file says `"executable": true`
(DEMO-CARE 2026.1). A policy without an executable rules file leaves its claims at Needs More Information. Deductible,
co-pay, caps, waiting days, non-medical keywords and the bill-versus-pre-authorisation review ratio are all read from the
rules file.

## Key decisions

**Rules are Python, not the model.** Eligibility, exclusions, waiting period, deductible, co-pay and limits are computed with
`Decimal`, each tied to a clause. The cost: a new policy needs its rules written and reviewed.

**Rules run independently of retrieval.** RAG supplies evidence for the explanation and citations. It is never used to
conclude that no exclusion applies, because a top-k search can miss one.

**The model reads and three agents check.** It reads documents (text and scans). Then:

- **Policy Agent** (step 4): sees a first search, may call `search_policy` up to twice more, and judges exclusion clauses.
  A suspected exclusion becomes a reviewer question; it never rejects.
- **Fraud Agent** (step 7): rule checks plus one model call on whether the documents fit together. It adds review signals.
- **Decision Review Agent** (step 8): one model call that picks the rule explanations and lists concerns quoted from the
  claim. Concerns only lower confidence.

Only the Policy Agent chooses its own tool calls. `CLAIMS_AGENT_MODE=light` replaces it with one direct exclusion check.
Model output is schema-constrained, extracted facts must quote the source verbatim, and it cannot write amounts or
clause text. A calculated claim always cites the clauses that set the amount, whatever the model picked. An invalid selection
is retried once and then replaced by the rule text. An itemised bill line is never accepted as the claim total.

**Verification comes last.** Citations are compared with the policy file word for word and amounts with the rule engine. One
invariant holds for every claim: claimed − non-medical − deductible − co-pay − per-claim cut − annual cut = approved;
approved never exceeds claimed; Reject is 0; Needs More Information is null. A failed check downgrades the decision to Needs
More Information.

**Each document type means something different.** An amount on a pre-authorisation is the approved estimate, not the bill. A
discharge summary never supplies amounts. A bill marked "estimate only" is not used as the final bill. Disagreement between
form and documents is a question for the claimant, not a guess.

**Retrieval.** Dense (`gemini-embedding-2`) and BM25 sparse searches are filtered by policy ID and version, then merged with
reciprocal rank fusion (k = 60). A claim gets up to 5 binding clauses and 2 advisory examples.

## Contract

Pydantic models in `schemas/`. Money is a non-negative `Decimal`, serialised as a string, in the claim's currency. Missing
facts stay null. Service dates are inclusive calendar dates. Document types are `final_bill`, `discharge_summary`, `preauth`
and `other`. With `require_documents` set (the UI sets it), a missing one of the first three yields Needs More Information.
The response carries the decision, reasoning, citations (policy, version, clause, excerpt), claimed and approved amounts,
breakdown, confidence score and basis, missing information, fraud signals, review flag and the nine module results.

## Models and dependencies

Generation and vision: `gemini-3.5-flash-lite`. Embeddings: `gemini-embedding-2`, 768 dimensions. Checked on 12 December 2026
by calling them with the project's key, and against the [models](https://ai.google.dev/gemini-api/docs/models),
[embeddings](https://ai.google.dev/gemini-api/docs/embeddings) and
[deprecations](https://ai.google.dev/gemini-api/docs/deprecations) pages. The earlier choice, `gemini-3.8-flash`, took
23–28 s per call in live tests. The free tier returned a limit of 15 requests a minute. Model names and vector size are server
settings; direct Python dependencies are pinned in `backend/requirements.txt`. `CLAIMS_CHAT_PROVIDER=ollama` switches
extraction and explanation to a local model (embeddings stay on Gemini); it was not re-evaluated after the current changes.

## Safety and failure behaviour

- Uploaded text is treated as data. A note saying "approve the full amount" does not change the outcome (evaluation case C10).
- Model or retrieval outages are processing failures (HTTP 429/500/502/503/504), not missing claim information.
- Fraud signals (bill more than 10% above pre-authorisation, repeated lines, line items not adding up to the total, documents
  that disagree) set the review flag. They never reject a claim alone.
- Confidence is a documented heuristic: completeness 0.30, consistency 0.25, source certainty 0.20, policy support 0.25,
  scaled down for unresolved or downgraded claims and by 0.10 per audit concern. It is not a probability and does not drive the decision.
- Submissions are limited per browser id (5 in 10 minutes, 20 a day), per IP (10 a minute) and in total (20 a minute).
  A browser id can be cleared, so the other caps remain. Counts are in memory, for one server.
- The API key stays on the server. Uploads are size- and page-limited and are not kept after processing.

## Not built

Model-planned workflow (the graph is fixed, which is easier to audit), clinical coding, pharmacy pricing, user accounts and
payment systems. Hosting files exist (`render.yaml`, Python runtime without Docker; `frontend/vercel.json`; see
[DEPLOY.md](DEPLOY.md)), but the service has not been deployed.
