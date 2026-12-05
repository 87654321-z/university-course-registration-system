"""任务 1：对数据库结构、样例数据和多表查询做可重复的实际检查。"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from scripts.generate_data import generate_data
from src.db import get_connection
from src.queries import dashboard_data, section_overview, student_schedule


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_COUNTS = {
    "Students": 600,
    "Instructors": 40,
    "Courses": 50,
    "Sections": 100,
    "Enrollments": 4000,
}
EXPECTED_COLUMNS = {
    "Students": ["student_id", "student_no", "name", "major", "year", "email"],
    "Instructors": ["instructor_id", "employee_no", "name", "department", "email"],
    "Courses": ["course_id", "course_code", "title", "credits", "department"],
    "Sections": [
        "section_id", "course_id", "instructor_id", "term", "section_no",
        "capacity", "schedule", "room",
    ],
    "Enrollments": ["enrollment_id", "student_id", "section_id", "enrolled_at"],
}
EXPECTED_INDEXES = {
    "idx_enrollments_student",
    "idx_sections_term",
    "idx_courses_department",
}


def add_check(checks: list[dict], name: str, passed: bool, detail: str) -> None:
    checks.append({"name": name, "passed": bool(passed), "detail": detail})


def run_check(db_path: Path) -> dict:
    counts = generate_data(db_path, reset=True)
    checks: list[dict] = []
    with get_connection(db_path) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_issues = [dict(row) for row in connection.execute("PRAGMA foreign_key_check")]
        columns = {
            table: [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]
            for table in EXPECTED_COLUMNS
        }
        indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
            )
        }
        foreign_keys_enabled = connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        orphan_enrollments = connection.execute(
            """SELECT COUNT(*) FROM Enrollments e
               LEFT JOIN Students st ON st.student_id = e.student_id
               LEFT JOIN Sections se ON se.section_id = e.section_id
               WHERE st.student_id IS NULL OR se.section_id IS NULL"""
        ).fetchone()[0]
        over_capacity = connection.execute(
            """SELECT COUNT(*) FROM (
                   SELECT s.section_id
                   FROM Sections s LEFT JOIN Enrollments e ON e.section_id = s.section_id
                   GROUP BY s.section_id, s.capacity
                   HAVING COUNT(e.enrollment_id) > s.capacity
               )"""
        ).fetchone()[0]

    overview = section_overview(db_path)
    schedule = student_schedule(db_path, 1)
    metrics, popular, departments = dashboard_data(db_path)

    add_check(checks, "五张核心表数量", counts == EXPECTED_COUNTS, f"实际={counts}")
    add_check(checks, "数据库完整性", integrity == "ok", f"PRAGMA integrity_check={integrity}")
    add_check(checks, "外键功能开启", foreign_keys_enabled, f"PRAGMA foreign_keys={int(foreign_keys_enabled)}")
    add_check(checks, "外键一致性", not foreign_key_issues and orphan_enrollments == 0,
              f"foreign_key_check={len(foreign_key_issues)} 条，孤立选课={orphan_enrollments} 条")
    add_check(checks, "表结构字段", columns == EXPECTED_COLUMNS, f"五表字段={columns}")
    add_check(checks, "基础索引", EXPECTED_INDEXES.issubset(indexes),
              f"预期={sorted(EXPECTED_INDEXES)}，实际显式索引={sorted(indexes)}")
    add_check(checks, "班次容量不变量", over_capacity == 0, f"超容量班次={over_capacity}")
    add_check(checks, "班次-课程-教师-选课聚合查询",
              len(overview) == EXPECTED_COUNTS["Sections"] and (overview["剩余名额"] >= 0).all(),
              f"返回={len(overview)} 行，最小剩余名额={int(overview['剩余名额'].min())}")
    add_check(checks, "学生课表多表查询", not schedule.empty,
              f"学生ID=1，返回={len(schedule)} 行，字段={list(schedule.columns)}")
    expected_metrics = {
        "学生": 600, "教师": 40, "课程": 50, "开课班次": 100, "选课记录": 4000,
    }
    add_check(checks, "仪表板聚合查询",
              metrics == expected_metrics and not popular.empty and not departments.empty,
              f"指标={metrics}，热门课程={len(popular)} 行，院系={len(departments)} 行")

    passed = sum(item["passed"] for item in checks)
    return {
        "status": "actual",
        "executed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "database": str(db_path),
        "seed": 20261202,
        "counts": counts,
        "passed": passed,
        "total": len(checks),
        "checks": checks,
    }


def render_markdown(result: dict) -> str:
    rows = "\n".join(
        f"| {i} | {item['name']} | {'通过' if item['passed'] else '失败'} | {item['detail']} |"
        for i, item in enumerate(result["checks"], start=1)
    )
    return f"""# 任务 1：数据库与 SQL 实际检查报告

> 本报告由 `python -m scripts.task1_database_sql_check` 实际执行生成，不含估算或伪造数据。

- 执行时间：{result['executed_at']}
- 固定随机种子：{result['seed']}
- 检查结果：**{result['passed']}/{result['total']} 通过**
- 临时数据库：检查结束后自动删除，不改动演示数据库

| 序号 | 检查项 | 结果 | 实际证据 |
|---:|---|---|---|
{rows}

## 结论

五张核心表、主外键关系、基础索引、容量不变量、三类多表查询和 600/40/50/100/4000 样例数据均已用独立临时数据库验证。详细原始结果见 `outputs/task1_database_sql_results.json`。
"""


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="运行任务 1 数据库与 SQL 实际检查")
    parser.add_argument("--output", default="outputs/task1_database_sql_results.json")
    parser.add_argument("--report", default="outputs/任务1数据库与SQL检查报告.md")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="university_task1_") as temp_dir:
        result = run_check(Path(temp_dir) / "task1_validation.db")
    result["database"] = "独立临时数据库（运行结束后已删除）"

    output = (ROOT / args.output).resolve()
    report = (ROOT / args.report).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    report.write_text(render_markdown(result), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["passed"] != result["total"]:
        raise SystemExit("任务 1 检查未全部通过")


if __name__ == "__main__":
    main()
