"""LangGraph workflow: run the nine modules in order and collect one result from each.

Also builds the default retriever (policy clauses plus advisory past decisions).
"""

from collections.abc import Callable, Sequence

from langgraph.graph import END, START, StateGraph
from qdrant_client import QdrantClient

from ..core.config import Settings
from ..schemas import ClaimIntake
from ..schemas.decision import VerificationResult
from ..schemas.evidence import RankedEvidence
from ..services.documents.reader import PageText, model_transcriber
from ..services.llm.extractor import ExtractionError
from ..services.rag.retriever import retrieve
from .modules import MODULES
from .state import AdjudicationState, PipelineDeps, UploadedDocument

PIPELINE_STAGES: tuple[tuple[str, str], ...] = tuple((module.KEY, module.LABEL) for module in MODULES)


def default_transcriber(settings: Settings) -> Callable[[bytes, str], str]:
    """Lazily initialize the multimodal transcriber only if visual extraction runs."""
    transcriber: Callable[[bytes, str], str] | None = None

    def transcribe(data: bytes, mime: str) -> str:
        """Read a scanned page with the vision model."""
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
        """Search the policy, or return nothing if search is off."""

        def search(history: bool, limit: int):
            return retrieve(
                client, collection, embed_fn, claim, policy_id, policy_version, history=history, limit=limit
            )

        return [*search(False, clause_limit), *search(True, history_limit)]

    return _retrieve


def build_adjudication_graph(deps: PipelineDeps | None = None):
    """Compile a straight line graph: one node per module."""
    resolved = deps or PipelineDeps()

    def node(module):
        """Wrap one module as a graph step that reports its progress."""

        def run(state: AdjudicationState):
            """Run the module and record its result."""
            if resolved.on_stage:
                resolved.on_stage(module.KEY, "running")
            updates, module_result = module.run(state, resolved)
            if resolved.on_stage:
                resolved.on_stage(module.KEY, "completed")
            return {**updates, "modules": [*state.get("modules", []), module_result]}

        return run

    graph = StateGraph(AdjudicationState)
    previous = START
    for module in MODULES:
        graph.add_node(module.KEY, node(module))
        graph.add_edge(previous, module.KEY)
        previous = module.KEY
    graph.add_edge(previous, END)
    return graph.compile()


def run_adjudication_pipeline(
    claim: ClaimIntake,
    uploads: Sequence[UploadedDocument] = (),
    preextracted_pages: dict[str, list[PageText]] | None = None,
    *,
    deps: PipelineDeps | None = None,
) -> VerificationResult:
    """Execute the workflow and return the verified result, including every module's result."""
    state = build_adjudication_graph(deps).invoke(
        {"claim": claim, "uploads": list(uploads), "preextracted_pages": preextracted_pages or {}}
    )
    verification = state["verification"]
    response = verification.response.model_copy(update={"modules": state["modules"]})
    return verification.model_copy(update={"response": response})
