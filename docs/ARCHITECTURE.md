# Architecture note

## Flow

```
React UI ──form + files──► FastAPI ──► LangGraph (9 nodes in a straight line) ──► verified JSON
                              │              │                │
                           MongoDB        Gemini           Qdrant (dense + BM25)
                     (claims, progress)  (read, explain)   (policy clauses)
                                             ▲
                        knowledge_base/: policy wording + machine-readable rules
```

Each node is one file in `backend/app/pipeline/modules/` and returns a `ModuleResult`, so the code, the API response and the
claim screen use the same nine names. `pipeline/adjudication.py` only wires them in order. The work itself is in `services/`.

## Key decisions

**Rules are Python, not the model.** Eligibility, exclusions, waiting period, deductible, co-pay and limits come from
`structured_rules/demo-care.json`, each tied to a clause, and are computed with `Decimal`. The same claim gives the same amount,
and every amount can be traced to a clause. The cost: a new policy needs its rules written and reviewed.

**Rules run independently of retrieval.** RAG supplies evidence for the explanation and the citations. It is never used to
conclude that no exclusion applies, because a top-k search can miss one.

**The model has two jobs.** It reads documents (text, scans) and it chooses which rule results explain the decision. Its
output is schema-constrained. Extracted facts must quote the source verbatim. It cannot write amounts or clause text.

**Verification comes last.** Citations are compared with the policy file word for word, amounts with the rule engine. A failed
check downgrades the decision to Needs More Information instead of returning it.

**Each document type means something different.** An amount on a pre-auth is the approved estimate, not the bill. Doctor notes
never supply amounts. Disagreement between form and documents is a question for the claimant, not a guess.

**Retrieval.** Policy text is indexed by clause. Dense (`gemini-embedding-2`, 768 dimensions) and BM25 sparse results are
merged with reciprocal rank fusion, filtered by policy ID and version before ranking.

## Safety and failure behaviour

- Uploaded text is treated as data. A note saying "approve the full amount" does not change the outcome (evaluation case C10).
- Model or database outages are reported as processing failures (HTTP 429/502/503/504), not as missing claim information.
- Fraud signals (bill more than 10% above pre-auth, repeated line items, totals that do not add up, documents that disagree)
  set the review flag. They never reject a claim alone.
- Confidence is a documented heuristic: completeness 0.30, consistency 0.25, source certainty 0.20, policy support 0.25,
  scaled down for unresolved claims. It is not a probability and does not drive the decision.

## Not built

Agent tool-calling (optional in the assignment; a fixed graph is easier to audit), clinical coding, pharmacy pricing, user
accounts, and payment systems.
