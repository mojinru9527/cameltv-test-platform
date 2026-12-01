"""TC-AIQE-005 聚合校验：两节点资源锁串行 + DB 恰好一行。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pymysql

TITLE = "AIQE-TC005-shared"


def artifact(out_dir: Path, name: str, payload) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    (out_dir / name).write_bytes(body)
    return {"name": name, "path": str(out_dir / name), "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="work-logs/evidence/aiqe-v162/product/TC-AIQE-005")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    run_id = os.environ["AIQE_TC005_RUN_ID"]
    platform_db = os.environ["AIQE_PLATFORM_DB"]
    con = sqlite3.connect("file:" + platform_db + "?mode=ro", uri=True)
    try:
        cur = con.cursor()
        rows = {r[0]: r for r in cur.execute("select node_key,status,started_at,finished_at from node_runs where run_id=?", (run_id,))}
    finally:
        con.close()
    a = rows.get("a")
    b = rows.get("b")
    db = pymysql.connect(
        host=os.environ["FUTUREWAYU_DB_HOST"],
        port=int(os.environ.get("FUTUREWAYU_DB_PORT", "3360")),
        user=os.environ["FUTUREWAYU_DB_USER"],
        password=os.environ["FUTUREWAYU_DB_PASSWORD"],
        database=os.environ.get("FUTUREWAYU_DB_NAME", "hz"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=15,
    )
    try:
        cur = db.cursor()
        cur.execute("select count(*) n from hz_banner_activity where title=%s", (TITLE,))
        count = int(cur.fetchone()["n"])
        cur.execute("select id,title,status,platform from hz_banner_activity where title=%s", (TITLE,))
        row = cur.fetchone()
    finally:
        db.close()
    checks = {
        "concurrent.requests_all_responded": bool(a and b and a[1] == "PASSED" and b[1] == "PASSED"),
        "db.exactly_one_row": count == 1,
        "data.no_cross_tenant_leak": bool(row and row.get("title") == TITLE and row.get("platform") == "mini_program"),
        "lock.serialized_execution": bool(a and b and b[2] and a[3] and str(b[2]) >= str(a[3])),
    }
    assertions = [{"assertion_key": k, "status": "PASS" if v else "FAIL", "actual": v} for k, v in checks.items()]
    result = {
        "result": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "assertions": assertions,
        "nodes": {"a": a, "b": b},
        "db_count": count,
        "db_row": row,
        "finished_at": datetime.now(UTC).isoformat(),
    }
    artifacts = [
        artifact(out_dir, "node-timestamps.json", {"a": a, "b": b}),
        artifact(out_dir, "db-count.json", {"count": count, "row": row}),
        artifact(out_dir, "assertion-report.json", assertions),
    ]
    result["artifacts"] = artifacts
    if os.environ.get("AIQE_TC_RESULT_PATH"):
        Path(os.environ["AIQE_TC_RESULT_PATH"]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
