import hashlib
import math
import re
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import or_
from app.core.config import settings
from app.db.models import Document, ExtractedInvoice


def compute_embedding(text: str, dim: int = 128) -> List[float]:
    """
    Uses OpenAI embeddings when configured; falls back to a deterministic
    hashed n-gram bag-of-features vector so semantic search works offline/in tests.
    """
    if settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
        from openai import OpenAI
        client = OpenAI(api_key=settings.OPENAI_API_KEY)
        resp = client.embeddings.create(
            model=settings.OPENAI_EMBEDDING_MODEL,
            input=text[:8000] or "empty",
        )
        return resp.data[0].embedding

    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    for tok in tokens:
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
        vec[h % dim] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def search_documents(
    db: Session,
    query: str = "",
    mode: str = "hybrid",
    status: str = None,
    supplier_name: str = None,
    needs_review: bool = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    q = db.query(Document)
    if status:
        q = q.filter(Document.status == status)
    if needs_review is not None:
        q = q.filter(Document.needs_review == needs_review)
    if supplier_name:
        q = q.join(ExtractedInvoice).filter(ExtractedInvoice.supplier_name.ilike(f"%{supplier_name}%"))

    docs = q.order_by(Document.created_at.desc()).all()

    if not query.strip():
        return [
            {
                "document_id": d.id,
                "filename": d.filename,
                "status": d.status,
                "needs_review": d.needs_review,
                "score": 1.0,
                "invoices_count": len(d.invoices),
            }
            for d in docs[:limit]
        ]

    q_lower = query.lower()
    q_vec = compute_embedding(query) if mode in ("semantic", "hybrid") else None

    scored = []
    for d in docs:
        kw_score = 0.0
        haystack = f"{d.filename} {d.raw_text or ''}".lower()
        inv_text = " ".join(
            f"{i.invoice_number or ''} {i.supplier_name or ''} {i.customer_name or ''}"
            for i in d.invoices
        ).lower()
        full_text = haystack + " " + inv_text

        if q_lower in full_text:
            kw_score = 1.0
        else:
            terms = [t for t in re.findall(r"[a-z0-9]+", q_lower) if len(t) > 1]
            if terms:
                hits = sum(1 for t in terms if t in full_text)
                kw_score = hits / len(terms)

        sem_score = 0.0
        if q_vec is not None and d.embedding_json:
            sem_score = cosine_similarity(q_vec, d.embedding_json)

        if mode == "keyword":
            final_score = kw_score
        elif mode == "semantic":
            final_score = sem_score
        else:
            final_score = 0.55 * kw_score + 0.45 * sem_score

        if final_score > 0.05:
            scored.append({
                "document_id": d.id,
                "filename": d.filename,
                "status": d.status,
                "needs_review": d.needs_review,
                "score": round(final_score, 4),
                "invoices_count": len(d.invoices),
            })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:limit]
