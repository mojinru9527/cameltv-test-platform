"""Retrieve project documents and active RAG hits without importing other projects' evidence."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import case, literal, or_, select
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk, KnowledgeSource
from app.models.lanhu_evidence import LanhuEvidenceJob, LanhuEvidencePage, LanhuOcrBlock
from app.models.qa_agent import QaAgentPack
from app.models.requirement import RequirementDocument
from app.qa_agent.business_knowledge import excerpt, matches_indexed_scenario, query_terms
from app.services.knowledge import search_service
from app.services.knowledge.sanitize import sanitize

logger = logging.getLogger(__name__)


def _matching_terms(query: str) -> list[str]:
    return sorted(query_terms(query), key=len, reverse=True)[:16]


def _rank_expr(terms, titles, contents):
    """Rank before limiting. Recent generic mentions must not hide an older exact title."""
    expressions = []
    for term in terms:
        weight = min(len(term), 6)
        for fields, multiplier in ((titles, 3), (contents, 1)):
            match = or_(*(col.icontains(term, autoescape=True) for col in fields))
            expressions.append(case((match, multiplier * weight), else_=0))
    return sum(expressions, literal(0))


def requirement_hits(db: Session, project_id: int, query: str, limit: int) -> list[dict[str, Any]]:
    terms = _matching_terms(query)
    if not terms:
        return []
    doc = RequirementDocument
    score = _rank_expr(terms, [doc.title], [doc.content]).label("relevance")
    rows = db.execute(
        select(doc.id, doc.title, doc.content, doc.version, score)
        .where(doc.project_id == project_id, score > 0)
        .order_by(score.desc(), doc.id.desc())
        .limit(limit)
    )
    return [
        {
            "id": row.id, "type": "requirement", "title": sanitize(row.title)[:160],
            "source_ref": f"requirement:{row.id}", "version": sanitize(row.version)[:40],
            "excerpt": excerpt(row.content, terms),
        }
        for row in rows
    ]


def lanhu_hits(
    db: Session, project_id: int, query: str, limit: int, *, job_id: int | None = None,
) -> list[dict[str, Any]]:
    terms = _matching_terms(query)
    if not terms and job_id is None:
        return []
    job, page, block = LanhuEvidenceJob, LanhuEvidencePage, LanhuOcrBlock
    # A page can have merged text that predates its OCR. Treat each representation
    # as a candidate, but never let an OCR block join by page ID alone.
    score = _rank_expr(
        terms, [page.page_name], [job.document_name, page.merged_text, page.dom_text, page.ocr_text],
    )
    if terms:
        has_block = select(block.id).where(
            block.project_id == project_id, block.job_id == job.id, block.page_id == page.id,
            or_(*(block.text.icontains(term, autoescape=True) for term in terms)),
        ).exists()
        score += case((has_block, 4), else_=0)
    score = score.label("relevance")
    stmt = (
        select(job.id, job.document_name, job.status, page, score).join_from(job, page, page.job_id == job.id)
        .where(job.project_id == project_id, page.project_id == project_id)
        .where(job.id == job_id if job_id is not None else score > 0)
        .order_by(score.desc(), job.id.desc(), page.order_index, page.id)
        .limit(limit)
    )
    rows = list(db.execute(stmt))
    if not rows:
        return []
    ids = [p.id for _, _, _, p, _ in rows]
    blocks: dict[tuple[int, int], list[str]] = {}
    block_score = _rank_expr(terms, [block.text], [block.text]).label("relevance")
    for b in db.execute(
        select(block.job_id, block.page_id, block.text, block_score)
        .where(block.project_id == project_id, block.page_id.in_(ids))
        .order_by(block_score.desc(), block.order_index, block.id).limit(400)
    ):
        blocks.setdefault((b.job_id, b.page_id), []).append(b.text)
    hits = []
    for jid, name, status, p, _ in rows:
        texts = [p.merged_text, p.dom_text, p.ocr_text, "\n".join(blocks.get((jid, p.id), []))]
        text = max(filter(None, texts), key=lambda s: sum(len(t) for t in terms if t in s.casefold()), default="")
        hits.append({
            "id": jid, "type": "lanhu_job", "name": sanitize(name)[:120],
            "status": status, "page": sanitize(p.page_name)[:120],
            "source_ref": f"lanhu_page:{p.id}", "excerpt": excerpt(text, terms, 2000 if job_id else 430),
        })
    return hits


def rag_hits(
    db: Session, project_id: int, query: str, limit: int, *, pack_slug: str | None = None,
) -> list[dict[str, Any]]:
    # Knowledge Center intentionally searches all statuses. Do not feed retired versions to AI.
    query = sanitize(query)
    terms = query_terms(query)
    if not terms:
        return []
    chunk, source = KnowledgeChunk, KnowledgeSource
    scoped = (
        select(chunk.id, chunk.content, source.source_type, source.source_ref)
        .join(source, source.id == chunk.source_id)
        .where(
            chunk.project_id == project_id, source.project_id == project_id,
            chunk.is_deleted.is_(False), source.is_deleted.is_(False),
            chunk.status == "active", source.status.in_(("parsed", "indexed")),
        )
    )
    bindings = select(QaAgentPack.slug).where(
        QaAgentPack.project_id == project_id, QaAgentPack.is_active.is_(True),
    )
    if pack_slug:
        bindings = bindings.where(QaAgentPack.slug == pack_slug)
    refs = {f"qa-pack:{slug}:business-scenarios" for slug in db.scalars(bindings)}
    scoped = scoped.where(or_(source.source_type != "qa_scenario", source.source_ref.in_(refs)))
    # Scope before ranking, even when retired editions outnumber the result
    # budget. Keep the knowledge center's default all-status search unchanged.
    eligible = scoped.with_only_columns(chunk.id, maintain_column_froms=True)
    if not db.scalar(eligible.limit(1)):
        return []
    has_vector = db.scalar(eligible.where(chunk.embedding_id != "").limit(1))
    hits = search_service.hybrid_search(
        db, project_id=project_id, query=query, top_k=limit * 3, mode="hybrid" if has_vector else "keyword",
        eligible=eligible,
    )
    if not hits:
        return []
    active = {row.id: row for row in db.execute(scoped.where(chunk.id.in_([h.chunk_id for h in hits])))}
    result: list[dict[str, Any]] = []
    for hit in hits:
        row = active.get(hit.chunk_id)
        if row is None:
            continue
        if row.source_type == "qa_scenario":
            # A nearest vector exists even for unrelated queries. Avoid treating a
            # coincidental word in an example or precondition as business intent.
            if row.source_ref not in refs or not any(t in row.content.casefold() for t in terms):
                continue
            if hit.chunk_type == "business_scenario" and not matches_indexed_scenario(
                hit.title, row.content, query, terms,
            ):
                continue
        result.append({
            "source_ref": f"knowledge:{hit.source_id}:{hit.chunk_id}",
            "title": sanitize(hit.title or hit.source_name)[:160],
            "score": round(hit.score, 5), "excerpt": sanitize(hit.snippet)[:450],
        })
    result.sort(key=lambda item: not item["title"].casefold().startswith(f"[{query.casefold().strip()}]"))
    return result[:limit]


def project_hits(
    db: Session, project_id: int, query: str, limit: int, *, pack_slug: str | None = None,
) -> dict[str, Any]:
    """Retain other channels when an optional source is down. Surface its absence."""
    missing: list[str] = []
    results: dict[str, Any] = {"unavailable_sources": missing}
    for key, get_hits in (
        ("requirement_hits", requirement_hits), ("lanhu_jobs", lanhu_hits), ("rag_hits", rag_hits),
    ):
        try:
            options = {"pack_slug": pack_slug} if key == "rag_hits" else {}
            results[key] = get_hits(db, project_id, query, limit, **options)
        except Exception as exc:
            logger.warning("QA knowledge source %s unavailable (%s)", key, type(exc).__name__)
            missing.append(key)
            results[key] = []
    return results
