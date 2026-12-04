"""Run the additive migration through upgrade/downgrade/upgrade in a disposable DB."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect


def test_sports_migration_roundtrip(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    database = tmp_path / "sports-migration.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{database.as_posix()}", "AUTO_CREATE_TABLES": "false"}
    for command in (("upgrade", "head"), ("downgrade", "20261122_v16_catalog_post_merge"), ("upgrade", "head")):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *command],
            cwd=backend,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        engine = create_engine(f"sqlite:///{database.as_posix()}")
        tables = set(inspect(engine).get_table_names())
        if command[0] == "downgrade":
            assert "sports_qa_sessions" not in tables and "sports_qa_suites" not in tables
        else:
            assert {"sports_qa_sessions", "sports_qa_suites"} <= tables
        assert {"sys_project", "version_task", "workflow_definitions"} <= tables
        engine.dispose()
