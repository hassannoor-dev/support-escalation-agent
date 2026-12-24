import json
from typing import Any
from google import genai
import psycopg
from pgvector.psycopg import register_vector
from psycopg import sql

from app.config import settings

gemini_client = genai.Client(api_key=settings.gemini_api_key)


def get_conn():
    conn = psycopg.connect(settings.database_url, autocommit=True)
    register_vector(conn)
    return conn


def init_db() -> None:
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            cur.execute(
                sql.SQL("""
                    CREATE TABLE IF NOT EXISTS kb_documents (
                        id SERIAL PRIMARY KEY,
                        title TEXT NOT NULL,
                        content TEXT NOT NULL,
                        embedding vector({dim}) NOT NULL,
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    );
                """).format(dim=sql.Literal(settings.embedding_dim))
            )
            cur.execute(
                sql.SQL("""
                    CREATE TABLE IF NOT EXISTS tickets (
                        ticket_id TEXT PRIMARY KEY,
                        message TEXT NOT NULL,
                        intent TEXT NOT NULL,
                        status TEXT NOT NULL,
                        needs_escalation BOOLEAN NOT NULL DEFAULT FALSE,
                        cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
                        response TEXT NOT NULL,
                        sources JSONB DEFAULT '[]'::jsonb,
                        updated_at TIMESTAMPTZ DEFAULT NOW()
                    );
                """)
            )

def embed_text(text: str) -> list[float]:
    result = gemini_client.models.embed_content(
        model=settings.gemini_embed_model,
        contents=text,
    )
    return list(result.embeddings[0].values)  # type: ignore[index,arg-type]


def upsert_document(title: str, content: str) -> int:
    emb = embed_text(f"{title}\n{content}")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_documents (title, content, embedding) VALUES (%s, %s, %s) RETURNING id;",
                (title, content, emb),
            )
            return cur.fetchone()[0]  # type: ignore[index]


def search_documents(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    emb = embed_text(query)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT title, content, 1 - (embedding <=> %s::vector) AS score
                FROM kb_documents
                ORDER BY embedding <=> %s::vector
                LIMIT %s;
                """,
                (emb, emb, top_k),
            )
            rows = cur.fetchall()
    return [{"title": r[0], "content": r[1], "score": round(float(r[2]), 4)} for r in rows]


def save_ticket(data: dict[str, Any]) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO tickets (ticket_id, message, intent, status, needs_escalation, cache_hit, response, sources, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, NOW())
                ON CONFLICT (ticket_id) DO UPDATE SET
                    intent = EXCLUDED.intent,
                    status = EXCLUDED.status,
                    needs_escalation = EXCLUDED.needs_escalation,
                    cache_hit = EXCLUDED.cache_hit,
                    response = EXCLUDED.response,
                    sources = EXCLUDED.sources,
                    updated_at = NOW();
                """,
                (
                    data["ticket_id"],
                    data["message"],
                    data["intent"],
                    data["status"],
                    data["needs_escalation"],
                    data["cache_hit"],
                    data["response"],
                    json.dumps(data.get("sources", [])),
                ),
            )


def get_ticket(ticket_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ticket_id, message, intent, status, needs_escalation, cache_hit, response, sources
                FROM tickets WHERE ticket_id = %s;
                """,
                (ticket_id,),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "ticket_id": row[0],
        "message": row[1],
        "intent": row[2],
        "status": row[3],
        "needs_escalation": row[4],
        "cache_hit": row[5],
        "response": row[6],
        "sources": row[7],
    }