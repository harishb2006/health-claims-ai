# Claims AI — requirements and deliverables

## Source and deadline
Source: company problem statement and email reproduced by the user (Harish B, Wissen Technologies GenAI R2 Demo Round). No independent PDF was available in the planning chat; compare against original files if present in repository. Deadline: Monday, 14 December 2026, 10:30 AM IST. Submission: reply all to original email. Objective: high-quality explainable GenAI warranty or healthcare adjudication using a strong knowledge base rather than complex multi-agent architecture. Healthcare variant selected.

## Company requirements (traceability IDs)
| ID | Requirement | Classification | Milestone |
|---|---|---|---|
| R01 | Accept free-text claim descriptions | Required | M05 |
| R02 | Accept structured claim fields | Required | M05 |
| R03 | Accept optional supporting documents | Required intake capability; attachment optional | M03 M05 |
| R04 | Extract claim type | Required | M05 |
| R05 | Extract product/service (healthcare treatment/service) | Required | M05 |
| R06 | Extract relevant dates | Required | M05 |
| R07 | Extract claim amount | Required | M05 |
| R08 | Extract symptoms/issue description | Required | M05 |
| R09 | Extract policy terms if available | Required | M05 |
| R10 | Build/use structured knowledge base | Required | M02 M03 |
| R11 | Include policy rules | Required | M02 M06 |
| R12 | Include coverage guidelines | Required | M02 M06 |
| R13 | Include exclusion lists | Required | M02 M06 |
| R14 | Include historical adjudication examples | Required | M02 M04 |
| R15 | Use RAG | Required | M03 M04 |
| R16 | Ground decisions in retrieved evidence | Required | M04 M07 M08 |
| R17 | Hybrid retrieval | Preferred; selected | M04 |
| R18 | Approve | Required | M06 M07 |
| R19 | Partially Approve | Required | M06 M07 |
| R20 | Reject | Required | M06 M07 |
| R21 | Needs More Information | Required | M05 M06 M07 |
| R22 | Clear reasoning | Required | M07 M08 |
| R23 | Cited policy clauses | Required | M07 M08 |
| R24 | Confidence score | Required | M08 |
| R25 | Handle missing information | Required | M05 M08 |
| R26 | Handle ambiguous claims | Required | M05 M07 M08 |
| R27 | Handle potential fraud signals | Required | M06 M08 |
| R28 | Structured output (JSON schema/Pydantic) | Required | M01 M07 M09 |
| R29 | Schema validation (Pydantic chosen) | Selected implementation of R28 | M01 M05 M09 |
| R30 | Clean FastAPI or equivalent service | Required | M01 M09 |
| R31 | Basic evaluation on synthetic or public sample claims | Required | M11 |
| R32 | Simple agent/tool use | Optional; omitted by design | N/A |
| R33 | React frontend/UI | Optional; selected | M10 |

Suggested company stack: Python, FastAPI, LangChain/LangGraph optional, Qdrant/Pinecone/Chroma, any strong LLM, React optional. No requirement for multi-agent design, database persistence, authentication or cloud deployment.

## Mandatory deliverables
| ID | Deliverable | Acceptance evidence | Milestone |
|---|---|---|---|
| D01 | Working claim adjudication service | Reproducible end-to-end API with all outcomes | M09 M11 |
| D02 | GitHub repo with clear README | Source, install/config/index/run/test/demo instructions | M12 |
| D03 | Demo covering 8–12 sample claims | Real pipeline runs with four outcomes and edge cases | M11 M12 |
| D04 | Short evaluation report | Actual accuracy, false positive/negative patterns, explanation quality, limitations | M11 M12 |
| D05 | Brief architecture document | System design, knowledge base, retrieval approach, key engineering decisions | M12 |

## User-selected project requirements
| ID | Requirement | Milestone |
|---|---|---|
| A01 | Professional responsive React/TypeScript UI | M10 |
| A02 | Claim form and decision screen, not chatbot | M10 |
| A03 | Approved amount and breakdown | M06 M09 M10 |
| A04 | Money/date/limits calculated in code | M06 |
| A05 | Clause-level policy chunks with traceable provenance | M02 M03 |
| A06 | Gemini generation/extraction; configured embedding provider | M01 M03 M05 M07 |
| A07 | Decision verification layer | M08 |
| A08 | Synthetic claim/member data only; synthetic plus public policy sources, separated | M02 M03 M11 |
| A09 | Attempt free deployment: Render backend, Vercel frontend, Qdrant Cloud; verify current limits | M12 |
| A10 | Demo script | M12 |
| A11 | Test/verify each milestone and stop for approval | All |
| A12 | Suggested git commit per milestone | All |
| A13 | TXT, native PDF, scanned PDF, JPG/PNG support | M03 M05 M10 |
| A14 | Dense + BM25 in Qdrant, policy-scoped retrieval | M03 M04 |
| A15 | Plain Python pipeline; no heavy agents | M01 M09 |

## Scope boundaries and conflicts
No direct conflict with supplied company text. UI, deployment, approved amount and multimodal document support go beyond explicit company requirements. Supporting documents are optional for claimant but intake support is in scope. Supabase is not necessary unless persistence becomes essential; omit for deadline. Use public policy documents with actual provenance and permissions, but do not claim full real-world public-policy adjudication unless rules are verified and implemented. Unknown or unsupported conditions are handled conservatively. Demo policies and claim data must be clearly labeled. No production medical or insurance advice, real patient data, payments, training, custom OCR model, advanced analytics or authentication system required.

## Global acceptance gates
All required IDs have implementation and test/demo evidence; preferred/optional scope and gaps explicitly recorded. Four outcomes, valid policy citations, deterministic amounts, confidence basis, missing info, ambiguity, fraud flags, JSON validation and clean service demonstrated. 8–12 independent expected outcomes defined before evaluation; measured results reported honestly. Local run documented even if deployment unavailable. User approves every milestone and submits manually.
