"""End-to-end LangGraph workflow connecting M03-M08 services in dependency order."""
import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from qdrant_client import QdrantClient

from ..core.config import Settings
from ..schemas import AdjudicationResponse, ClaimIntake
from ..schemas.claim import IntakeAssessment
from ..schemas.decision import AdjudicationDraft, VerificationResult
from ..schemas.evidence import RankedEvidence
from ..schemas.rules import RuleAssessment
from ..services.adjudicator import adjudicate
from ..services.claim_validator import KB
from ..services.document_processor import PageText, extract_document, model_transcriber
from ..services.entity_extractor import ExtractionError, extract_claim
from ..services.retrieval_service import retrieve
from ..services.rule_engine import evaluate_rules
from ..services.verifier import verify_adjudication


@dataclass(frozen=True)
class UploadedDocument:
    document_id: str
    filename: str
    mime_type: str
    data: bytes


PIPELINE_STAGES: tuple[tuple[str, str], ...] = (
    ("extract_documents", "Document Extraction"),
    ("extract_entities", "Entity Extraction & Validation"),
    ("retrieve_evidence", "Policy Retrieval"),
    ("evaluate_deterministic_rules", "Deterministic Policy Rules"),
    ("adjudicate_explanation", "Policy-Grounded Explanation"),
    ("verify_decision", "Verification & Confidence"),
)


@dataclass
class PipelineDeps:
    transcribe: Callable[[bytes, str], str] | None = None
    extract: Callable[[str], Any] | None = None
    retrieve: Callable[[ClaimIntake, str, str], list[RankedEvidence]] | None = None
    invoke_adjudicator: Callable | None = None
    knowledge_base: Path = field(default_factory=lambda: KB)
    on_stage: Callable[[str, str], None] | None = None


class AdjudicationState(TypedDict, total=False):
    claim: ClaimIntake
    uploads: list[UploadedDocument]
    preextracted_pages: dict[str, list[PageText]]
    pages: dict[str, list[PageText]]
    intake: IntakeAssessment
    hits: list[RankedEvidence]
    rules: RuleAssessment
    draft: AdjudicationDraft
    verification: VerificationResult
    response: AdjudicationResponse


def default_transcriber(settings: Settings) -> Callable[[bytes, str], str]:
    """Lazily initialize the multimodal transcriber only if visual extraction runs."""
    transcriber: Callable[[bytes, str], str] | None = None

    def transcribe(data: bytes, mime: str) -> str:
        nonlocal transcriber
        try:
            if transcriber is None:
                transcriber = model_transcriber(settings)
            return transcriber(data, mime)
        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError("Document visual transcription failed") from exc

    return transcribe


def make_retriever(
    client: QdrantClient,
    collection: str,
    embed_fn: Callable[[list[str]], list[list[float]]],
    *,
    clause_limit: int = 5,
    history_limit: int = 2,
) -> Callable[[ClaimIntake, str, str], list[RankedEvidence]]:
    """Create a scoped hybrid retriever returning binding clauses and advisory history."""

    def _retrieve(claim: ClaimIntake, policy_id: str, policy_version: str) -> list[RankedEvidence]:
        clauses = retrieve(
            client,
            collection,
            embed_fn,
            claim,
            policy_id,
            policy_version,
            history=False,
            limit=clause_limit,
        )
        history = retrieve(
            client,
            collection,
            embed_fn,
            claim,
            policy_id,
            policy_version,
            history=True,
            limit=history_limit,
        )
        return [*clauses, *history]

    return _retrieve


def build_adjudication_graph(deps: PipelineDeps | None = None):
    """Compile the M03-M08 claim adjudication LangGraph workflow."""
    resolved = deps or PipelineDeps()

    def notify(stage: str, status: str) -> None:
        if resolved.on_stage is not None:
            resolved.on_stage(stage, status)

    def extract_documents(state: AdjudicationState) -> dict[str, Any]:
        notify("extract_documents", "running")
        pages: dict[str, list[PageText]] = {
            doc_id: list(doc_pages)
            for doc_id, doc_pages in state.get("preextracted_pages", {}).items()
        }
        for upload in state.get("uploads", []):
            with io.BytesIO(upload.data) as stream:
                extracted = extract_document(
                    stream,
                    upload.filename,
                    upload.mime_type,
                    transcribe=resolved.transcribe,
                )
            pages[upload.document_id] = extracted
        notify("extract_documents", "completed")
        return {"pages": pages}

    def extract_entities(state: AdjudicationState) -> dict[str, Any]:
        notify("extract_entities", "running")
        intake = extract_claim(
            state["claim"],
            state.get("pages"),
            extract=resolved.extract,
        )
        notify("extract_entities", "completed")
        return {"intake": intake}

    def retrieve_evidence(state: AdjudicationState) -> dict[str, Any]:
        notify("retrieve_evidence", "running")
        intake = state["intake"]
        claim = state["claim"]
        policy_id = intake.entities.policy_id
        version = intake.applicable_policy_version
        if not policy_id or not version or resolved.retrieve is None:
            notify("retrieve_evidence", "completed")
            return {"hits": []}
        retrieval_claim = ClaimIntake(
            claim_id=claim.claim_id,
            submitted_on=claim.submitted_on,
            narrative=claim.narrative,
            entities=intake.entities,
            documents=claim.documents,
        )
        hits = resolved.retrieve(retrieval_claim, policy_id, version)
        notify("retrieve_evidence", "completed")
        return {"hits": list(hits)}

    def evaluate_deterministic_rules(state: AdjudicationState) -> dict[str, Any]:
        notify("evaluate_deterministic_rules", "running")
        rules = evaluate_rules(state["intake"], knowledge_base=resolved.knowledge_base)
        notify("evaluate_deterministic_rules", "completed")
        return {"rules": rules}

    def adjudicate_explanation(state: AdjudicationState) -> dict[str, Any]:
        notify("adjudicate_explanation", "running")
        draft = adjudicate(
            state["intake"],
            state["rules"],
            state.get("hits", ()),
            invoke=resolved.invoke_adjudicator,
        )
        notify("adjudicate_explanation", "completed")
        return {"draft": draft}

    def verify_decision(state: AdjudicationState) -> dict[str, Any]:
        notify("verify_decision", "running")
        verification = verify_adjudication(
            state["intake"],
            state["rules"],
            state["draft"],
            state.get("hits", ()),
            knowledge_base=resolved.knowledge_base,
        )
        notify("verify_decision", "completed")
        return {"verification": verification, "response": verification.response}

    graph = StateGraph(AdjudicationState)
    graph.add_node("extract_documents", extract_documents)
    graph.add_node("extract_entities", extract_entities)
    graph.add_node("retrieve_evidence", retrieve_evidence)
    graph.add_node("evaluate_deterministic_rules", evaluate_deterministic_rules)
    graph.add_node("adjudicate_explanation", adjudicate_explanation)
    graph.add_node("verify_decision", verify_decision)

    graph.add_edge(START, "extract_documents")
    graph.add_edge("extract_documents", "extract_entities")
    graph.add_edge("extract_entities", "retrieve_evidence")
    graph.add_edge("retrieve_evidence", "evaluate_deterministic_rules")
    graph.add_edge("evaluate_deterministic_rules", "adjudicate_explanation")
    graph.add_edge("adjudicate_explanation", "verify_decision")
    graph.add_edge("verify_decision", END)
    return graph.compile()


def run_adjudication_pipeline(
    claim: ClaimIntake,
    uploads: Sequence[UploadedDocument] = (),
    preextracted_pages: dict[str, list[PageText]] | None = None,
    *,
    deps: PipelineDeps | None = None,
) -> VerificationResult:
    """Execute the compiled LangGraph workflow and return the verified result."""
    compiled = build_adjudication_graph(deps)
    result = compiled.invoke(
        {
            "claim": claim,
            "uploads": list(uploads),
            "preextracted_pages": preextracted_pages or {},
        }
    )
    return result["verification"]
