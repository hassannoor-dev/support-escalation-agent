from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import psycopg
import redis

from app.agent import agent_app
from app.config import settings
from app.db import get_ticket, init_db, save_ticket, upsert_document


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Support & Escalation Agent API", version="1.0.0", lifespan=lifespan)


class TicketRequest(BaseModel):
    ticket_id: str
    message: str


class DocumentRequest(BaseModel):
    title: str
    content: str


class ApprovalRequest(BaseModel):
    approved: bool
    note: str = ""


@app.get("/health")
def health_check():
    status = {"api": "ok", "postgres": "error", "pgvector": "error", "redis": "error"}
    try:
        with psycopg.connect(settings.database_url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector';")
                row = cur.fetchone()
                status["postgres"] = "ok"
                status["pgvector"] = row[0] if row else "missing"
    except Exception as e:
        status["postgres"] = str(e)

    try:
        if redis.from_url(settings.redis_url).ping():
            status["redis"] = "ok"
    except Exception as e:
        status["redis"] = str(e)
    return status


@app.post("/documents/ingest")
def ingest_document(doc: DocumentRequest):
    doc_id = upsert_document(doc.title, doc.content)
    return {"id": doc_id, "title": doc.title, "status": "indexed"}


@app.post("/tickets")
def process_ticket(ticket: TicketRequest):
    return agent_app.invoke(
        {
            "ticket_id": ticket.ticket_id,
            "message": ticket.message,
            "intent": "",
            "status": "",
            "cache_hit": False,
            "needs_escalation": False,
            "sources": [],
            "response": "",
        }
    )


@app.get("/tickets/{ticket_id}")
def fetch_ticket(ticket_id: str):
    record = get_ticket(ticket_id)
    if not record:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return record


@app.post("/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id: str, body: ApprovalRequest):
    record = get_ticket(ticket_id)
    if not record:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if record["status"] != "pending_human_approval":
        raise HTTPException(status_code=400, detail=f"Ticket is not pending approval (status={record['status']})")

    record["status"] = "approved_and_closed" if body.approved else "rejected_and_closed"
    record["response"] = (
        f"Human reviewer {'APPROVED' if body.approved else 'REJECTED'} escalation. "
        f"{body.note}".strip()
    )
    save_ticket(record)
    return record