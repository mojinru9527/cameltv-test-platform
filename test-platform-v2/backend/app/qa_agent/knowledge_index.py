"""Project-bound import of versioned QA planning material. No network or model calls."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk, KnowledgeSource
from app.models.qa_agent import QaAgentPack
from app.qa_agent.business_knowledge import GUIDANCE, format_rule
from app.qa_agent.schema import BusinessScenario, ProjectPackConfig
from app.services.knowledge.chunk_service import make_chunks
from app.services.knowledge.sanitize import sanitize
from app.services.knowledge.source_service import content_hash, record_source

SOURCE_TYPE = "qa_scenario"


def _snapshot(pack: ProjectPackConfig) -> tuple[str, list[dict[str, Any]]]:
    chunks: list[dict[str, Any]] = []
    for rule in pack.sources.business_rules:
        if not rule.get("oracle_layer"):
            continue
        scenario = BusinessScenario.model_validate(rule)
        chunks.append({
            "chunk_type": "business_scenario",
            "title": sanitize(f"[{scenario.id}] {scenario.title}"),
            "content": format_rule(rule, include_keywords=True),
            "tags": [pack.slug, scenario.id, scenario.oracle_layer, scenario.scope],
        })
    if not chunks:
        raise ValueError("该配置包没有可入库的结构化场景")
    raw = "\n\n".join([GUIDANCE, *(chunk["content"] for chunk in chunks)])
    return raw, chunks


def sync_scenarios(
    db: Session, *, project_id: int, pack: ProjectPackConfig, apply: bool = False,
    expected_hash: str | None = None,
) -> dict[str, Any]:
    """Preview by default. Caller owns the transaction, including any rollback.

    A changed edition requires the exact current digest. Never resurrect an
    archived edition or replace a user-edited source implicitly.
    """
    binding = db.scalar(select(QaAgentPack.id).where(
        QaAgentPack.project_id == project_id, QaAgentPack.slug == pack.slug,
        QaAgentPack.is_active.is_(True),
    ))
    if not binding:
        raise ValueError("项目未启用指定的配置包，已停止导入")
    raw, chunks = _snapshot(pack)
    ref = f"qa-pack:{pack.slug}:business-scenarios"
    digest = content_hash(raw)
    versions = list(db.scalars(select(KnowledgeSource).where(
        KnowledgeSource.project_id == project_id, KnowledgeSource.source_type == SOURCE_TYPE,
        KnowledgeSource.source_ref == ref,
    )))
    active = [s for s in versions if s.status in {"parsed", "indexed"} and not s.is_deleted]
    if len(active) > 1:
        raise ValueError("同一项目有多个当前场景版本，需先核对")
    old = active[0] if active else None
    previous = old.content_hash if old else None
    result: dict[str, Any] = {
        "project_id": project_id, "pack": pack.slug, "source_ref": ref,
        "hash": digest, "previous_hash": previous, "chunks": len(chunks),
        "action": "preview", "created": 0,
    }
    old_chunks: list[KnowledgeChunk] = []
    if old:
        old_chunks = list(db.scalars(select(KnowledgeChunk).where(
            KnowledgeChunk.project_id == project_id, KnowledgeChunk.source_id == old.id,
            KnowledgeChunk.status == "active", KnowledgeChunk.is_deleted.is_(False),
        ).order_by(KnowledgeChunk.id)))
        current = "\n\n".join([GUIDANCE, *(c.content for c in old_chunks)])
        if content_hash(current) != previous or content_hash(old.raw_content) != previous:
            raise ValueError("已入库内容与原摘要不一致，请先复核人工改动")
        if previous == digest:
            return {**result, "source_id": old.id, "action": "unchanged"}
    if not apply:
        return result
    if previous != expected_hash:
        raise ValueError("当前版本已变化。请预览并核对 previous_hash 后再明确指定替换版本")
    if any(s.content_hash == digest for s in versions):
        raise ValueError("该版本已归档或被删除，禁止自动恢复")
    row = record_source(
        db, project_id=project_id, source_type=SOURCE_TYPE, source_id=None,
        title=sanitize(f"{pack.display_name} · 业务测试场景"), source_ref=ref,
        raw_content=raw, version=digest[:12],
        metadata={"pack": pack.slug, "scenarios": len(chunks), "purpose": "planning_only"},
    )
    if row is None:
        raise ValueError("同内容知识源已存在，未写入")
    row.para_category = "project"
    row.module_name = "业务测试场景"
    created = make_chunks(db, row, chunks)
    if created != len(chunks):
        raise ValueError("知识切片数量与场景数量不一致，停止导入")
    if old:
        old.status = "superseded"
        for c in old_chunks:
            c.status = "superseded"
    db.flush()
    return {**result, "source_id": row.id, "action": "imported", "created": created}
