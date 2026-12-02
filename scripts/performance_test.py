from __future__ import annotations

import argparse
import json
import platform
import sqlite3
import statistics
import time
from datetime import datetime
from pathlib import Path

from src.db import get_connection, resolve_db_path, table_counts

INDEX_NAME = "idx_enrollments_section_status_test"


def timed_queries(connection: sqlite3.Connection, section_ids: list[int], repetitions: int) -> list[float]:
    samples: list[float] = []
    query = "SELECT COUNT(*) FROM Enrollments WHERE section_id = ?"
    for run in range(7):
        started = time.perf_counter()
        for i in range(repetitions):
            connection.execute(query, (section_ids[i % len(section_ids)],)).fetchone()
        elapsed_ms = (time.perf_counter() - started) * 1000
        if run > 0:  # 第一轮预热，不进入统计
            samples.append(elapsed_ms)
    return samples


def run_benchmark(db_path: str | Path, repetitions: int = 2000) -> dict:
    counts = table_counts(db_path)
    if counts["Enrollments"] == 0:
        raise RuntimeError("数据库没有选课数据，请先运行数据生成脚本")
    with get_connection(db_path) as connection:
        section_ids = [row[0] for row in connection.execute("SELECT section_id FROM Sections ORDER BY section_id")]
        connection.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")
        connection.commit()
        before_plan = connection.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM Enrollments WHERE section_id = ?", (section_ids[0],)
        ).fetchall()
        before = timed_queries(connection, section_ids, repetitions)

        connection.execute(f"CREATE INDEX {INDEX_NAME} ON Enrollments(section_id)")
        connection.commit()
        after_plan = connection.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM Enrollments WHERE section_id = ?", (section_ids[0],)
        ).fetchall()
        after = timed_queries(connection, section_ids, repetitions)
        connection.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")
        connection.commit()

    before_median = statistics.median(before)
    after_median = statistics.median(after)
    return {
        "status": "actual",
        "executed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "database_counts": counts,
        "query": "SELECT COUNT(*) FROM Enrollments WHERE section_id = ?",
        "repetitions_per_run": repetitions,
        "measured_runs": 6,
        "before_ms": before,
        "after_ms": after,
        "before_median_ms": round(before_median, 3),
        "after_median_ms": round(after_median, 3),
        "speedup": round(before_median / after_median, 3) if after_median else None,
        "before_plan": [list(row) for row in before_plan],
        "after_plan": [list(row) for row in after_plan],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="运行索引前后查询性能实验")
    parser.add_argument("--db", default=None)
    parser.add_argument("--repetitions", type=int, default=2000)
    parser.add_argument("--output", default="outputs/performance_results.json")
    args = parser.parse_args()
    result = run_benchmark(resolve_db_path(args.db), args.repetitions)
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"结果已保存：{output}")


if __name__ == "__main__":
    main()

