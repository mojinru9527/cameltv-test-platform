"""Preview or import a local project's curated QA scenarios. No default database."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "test-platform-v2" / "backend"))

from app.models.knowledge import KnowledgeChunk
from app.qa_agent.knowledge_index import sync_scenarios
from app.qa_agent.pack_loader import discover_packs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", type=Path, required=True, help="Existing local platform SQLite file")
    parser.add_argument("--project-id", type=int, required=True)
    parser.add_argument("--pack", required=True)
    parser.add_argument("--apply", action="store_true", help="Persist the previewed local import")
    parser.add_argument("--expected-hash", help="Require this previous digest when superseding an edition")
    parser.add_argument("--embed", action="store_true", help="Use cached local embedding model for missing vectors")
    args = parser.parse_args()
    path = args.sqlite.resolve(strict=True)
    if not path.is_file() or str(path).startswith("\\\\"):
        parser.error("Expected a local SQLite file")
    if args.embed and not args.apply:
        parser.error("--embed requires --apply")
    pack = discover_packs(ROOT / "packs").get(args.pack)
    if not pack:
        parser.error("Unknown pack")
    uri = path.as_uri() + ("?mode=rw" if args.apply else "?mode=ro")
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True, timeout=10))
    with Session(engine) as db, db.begin():
        if args.apply:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        result = sync_scenarios(
            db, project_id=args.project_id, pack=pack,
            apply=args.apply, expected_hash=args.expected_hash,
        )
        if args.embed:
            os.environ["HF_HUB_OFFLINE"] = "1"
            from app.services.knowledge.vectorize import _embed_and_store

            chunks = list(db.scalars(select(KnowledgeChunk).where(
                KnowledgeChunk.project_id == args.project_id, KnowledgeChunk.source_id == result["source_id"],
                KnowledgeChunk.status == "active", KnowledgeChunk.is_deleted.is_(False),
                KnowledgeChunk.embedding_id == "",
            )))
            # Long scenario texts can exhaust ONNX memory when padded to the
            # longest text all at once. Keep the edition atomic across batches.
            batch_size = 4
            result["embedded"] = 0
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start:start + batch_size]
                count = _embed_and_store(db, batch)
                if count != len(batch):
                    raise RuntimeError("Local embedding unavailable. Transaction rolled back. Retry without --embed.")
                result["embedded"] += count
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
