"""The Policy Agent: the model searches the policy in its own words, then judges the exclusion clauses.

It gets one tool, search_policy, which only searches the claim's own policy. After at most two searches
it submits a verdict per exclusion clause, each with a quote from the claim. The verdicts are checked by
screen_exclusions, so an unsearched clause or an invented quote is dropped. It can never reject a claim.
"""

from collections.abc import Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from ...core.config import Settings
from ...schemas.evidence import ExclusionVerdict, RankedEvidence
from ..llm.explanation import ASK, checked_explanation
from ..llm.model import chat_model
from .exclusion_screen import INSTRUCTIONS as VERDICT_RULES
from .exclusion_screen import screen_exclusions

MAX_SEARCHES = 2
MAX_TURNS = MAX_SEARCHES + 2  # one call per search, one spare, then the verdicts

INSTRUCTIONS = (
    VERDICT_RULES + "\nYou are the policy agent. You are given the claim and the clauses a first search "
    f"found. Exclusions may use different words than the claim, so search up to {MAX_SEARCHES} more times "
    "with other wording for the treatment (a plain name, the body part or the medical speciality). "
    "Then call submit_verdicts for every exclusion clause you have seen. " + ASK
)


def _tool(name: str, description: str, properties: dict) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(properties)},
        },
    }


TOOLS = [
    _tool(
        "search_policy",
        "Search this claim's policy wording. Returns matching clauses.",
        {"query": {"type": "string", "description": "What to look for, e.g. 'dental treatment'"}},
    ),
    _tool(
        "submit_verdicts",
        "Submit one verdict per exclusion clause. Call this once, last.",
        {
            "verdicts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "clause_id": {"type": "string"},
                        "verdict": {"type": "string", "enum": ["applies", "unclear", "not_applicable"]},
                        "claim_quote": {"type": "string"},
                    },
                    "required": ["clause_id", "verdict", "claim_quote"],
                },
            },
            "explanation": {"type": "string", "description": "What you searched and found, in plain words"},
        },
    ),
]


class PolicyAgentFailed(RuntimeError):
    """The agent did not submit verdicts."""


def live_policy_agent(settings: Settings) -> Callable:
    """Gemini with the two tools, built on first use so the app starts without a key."""
    model = None

    def invoke(messages):
        """Call the model, creating it on first use."""
        nonlocal model
        if model is None:
            model = chat_model(settings).bind_tools(TOOLS)
        return model.invoke(messages)

    return invoke


def _listing(clauses: list[RankedEvidence]) -> str:
    return "\n".join(f"{hit.record_id} {hit.section or ''}: {hit.excerpt}" for hit in clauses) or "Nothing found."


def run_policy_agent(
    claim_text: str,
    first_hits: list[RankedEvidence],
    exclusion_ids: set[str],
    *,
    search: Callable[[str], list[RankedEvidence]],
    invoke: Callable,
) -> tuple[list[ExclusionVerdict], list[tuple[str, list[RankedEvidence]]], str | None]:
    """Return the checked verdicts, the agent's own searches as (query, hits) pairs, and its explanation."""
    searches = []
    seen = {hit.record_id: hit for hit in first_hits}
    messages = [
        SystemMessage(INSTRUCTIONS),
        HumanMessage(f"Claim:\n{claim_text}\n\nFirst search found:\n{_listing(first_hits)}"),
    ]
    for _ in range(MAX_TURNS):
        reply = invoke(messages)
        if not isinstance(reply, AIMessage) or not reply.tool_calls:
            raise PolicyAgentFailed("the agent answered without submitting verdicts")
        messages.append(reply)
        for call in reply.tool_calls:
            args = call.get("args") or {}
            if call["name"] == "submit_verdicts":
                exclusions = [hit for hit in seen.values() if hit.record_id in exclusion_ids]
                answered = {"verdicts": args.get("verdicts")}
                verdicts = screen_exclusions(claim_text, exclusions, lambda _messages: answered)
                # A dropped verdict means the explanation may describe something we rejected.
                if len(verdicts) != len(args.get("verdicts") or []):
                    return verdicts, searches, None
                sources = [claim_text, *(f"{hit.record_id} {hit.excerpt}" for hit in seen.values())]
                return verdicts, searches, checked_explanation(args.get("explanation"), *sources)
            query = str(args.get("query", "")).strip()
            if call["name"] != "search_policy" or not query or len(searches) >= MAX_SEARCHES:
                answer = "Search limit reached. Call submit_verdicts now."
            else:
                hits = [hit for hit in search(query) if hit.binding and hit.citation]
                searches.append((query, hits))
                seen.update((hit.record_id, hit) for hit in hits)
                answer = _listing(hits)
            messages.append(ToolMessage(answer, tool_call_id=call.get("id") or call["name"]))
    raise PolicyAgentFailed("the agent did not submit within its turn limit")
