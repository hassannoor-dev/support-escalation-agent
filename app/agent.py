import json
from typing import Any, Literal, TypedDict
from google import genai
from langgraph.graph import END, StateGraph
import redis

from app.config import settings
from app.db import save_ticket, search_documents

redis_client = redis.from_url(settings.redis_url, decode_responses=True)
gemini_client = genai.Client(api_key=settings.gemini_api_key)


class TicketState(TypedDict):
    ticket_id: str
    message: str
    intent: str
    status: str
    cache_hit: bool
    needs_escalation: bool
    sources: list[dict[str, Any]]
    response: str


def _generate_answer(message: str, docs: list[dict[str, Any]]) -> str:
    context = "\n\n".join(f"[{d['title']}] {d['content']}" for d in docs) if docs else "No KB docs found."
    prompt = (
        "You are a concise customer support agent. Answer strictly using the provided context.\n\n"
        f"Context:\n{context}\n\n"
        f"Customer: {message}"
    )
    resp = gemini_client.models.generate_content(
        model=settings.gemini_chat_model,
        contents=prompt,
    )
    return resp.text or "No response generated."


def classify_node(state: TicketState) -> dict[str, Any]:
    msg = state["message"].lower()
    if any(k in msg for k in ["refund", "chargeback", "lawsuit", "hacked", "compromised", "cancel account"]):
        return {"intent": "high_risk", "needs_escalation": True}
    if any(k in msg for k in ["password", "login", "reset", "pricing", "plan", "billing", "api key"]):
        return {"intent": "faq", "needs_escalation": False}
    return {"intent": "general", "needs_escalation": False}


def rag_node(state: TicketState) -> dict[str, Any]:
    cache_key = f"rag:{state['message'].strip().lower()}"
    cached = redis_client.get(cache_key)
    if cached:
        payload = json.loads(cached)
        return {
            "cache_hit": True,
            "status": "resolved",
            "sources": payload["sources"],
            "response": payload["response"],
        }

    docs = search_documents(state["message"], top_k=3)
    answer = _generate_answer(state["message"], docs)
    redis_client.setex(
        cache_key,
        settings.cache_ttl_seconds,
        json.dumps({"response": answer, "sources": docs}),
    )
    return {"cache_hit": False, "status": "resolved", "sources": docs, "response": answer}


def escalate_node(state: TicketState) -> dict[str, Any]:
    return {
        "cache_hit": False,
        "status": "pending_human_approval",
        "sources": [],
        "response": (
            f"Ticket {state['ticket_id']} flagged as high-risk ({state['intent']}). "
            "Paused for human approval before executing any account or refund action."
        ),
    }


def persist_node(state: TicketState) -> dict[str, Any]:
    save_ticket(dict(state))
    return {}


def route_after_classify(state: TicketState) -> Literal["escalate", "rag"]:
    return "escalate" if state["needs_escalation"] else "rag"


def build_graph():
    graph = StateGraph(TicketState)
    graph.add_node("classify", classify_node)
    graph.add_node("rag", rag_node)
    graph.add_node("escalate", escalate_node)
    graph.add_node("persist", persist_node)

    graph.set_entry_point("classify")
    graph.add_conditional_edges("classify", route_after_classify, {"escalate": "escalate", "rag": "rag"})
    graph.add_edge("rag", "persist")
    graph.add_edge("escalate", "persist")
    graph.add_edge("persist", END)
    return graph.compile()


agent_app = build_graph()