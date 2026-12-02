from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT_DIR / "data" / "university.db"
SCHEMA_PATH = ROOT_DIR / "schema.sql"


class ManagedConnection(sqlite3.Connection):
    """离开 with 块时既提交/回滚，也立即释放文件句柄。"""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    """解析数据库路径，允许用 UNIVERSITY_DB_PATH 覆盖默认值。"""
    raw_path = db_path or os.getenv("UNIVERSITY_DB_PATH") or DEFAULT_DB_PATH
    return Path(raw_path).expanduser().resolve()


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def initialize_database(db_path: str | Path | None = None) -> Path:
    path = resolve_db_path(db_path)
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(path) as connection:
        connection.executescript(schema)
    return path


def table_counts(db_path: str | Path | None = None) -> dict[str, int]:
    tables = ["Students", "Instructors", "Courses", "Sections", "Enrollments"]
    with get_connection(db_path) as connection:
        return {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
        }

