from __future__ import annotations

import argparse
import json
import sqlite3
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from src.db import get_connection, initialize_database
from src.services import CapacityExceededError, DuplicateEnrollmentError, enroll_student


def prepare_database(path: Path, capacity: int = 1) -> None:
    initialize_database(path)
    with get_connection(path) as connection:
        connection.executemany(
            "INSERT INTO Students(student_no,name,major,year,email) VALUES(?,?,?,?,?)",
            [("S001", "测试学生甲", "计算机", 1, "a@test.edu"), ("S002", "测试学生乙", "计算机", 1, "b@test.edu")],
        )
        connection.execute("INSERT INTO Instructors(employee_no,name,department,email) VALUES(?,?,?,?)", ("T001", "测试教师", "计算机", "t@test.edu"))
        connection.execute("INSERT INTO Courses(course_code,title,credits,department) VALUES(?,?,?,?)", ("DB001", "数据库", 3, "计算机"))
        connection.execute("INSERT INTO Sections(course_id,instructor_id,term,section_no,capacity,schedule,room) VALUES(1,1,'2026-1','01',?,'周一','A101')", (capacity,))


def run_checks() -> dict:
    checks: list[dict[str, str | bool]] = []
    with tempfile.TemporaryDirectory(prefix="university_checks_") as temp_dir:
        db_path = Path(temp_dir) / "checks.db"
        prepare_database(db_path)

        try:
            with get_connection(db_path) as connection:
                connection.execute("INSERT INTO Enrollments(student_id,section_id) VALUES(999,1)")
        except sqlite3.IntegrityError:
            checks.append({"name": "外键约束", "passed": True, "detail": "不存在的学生被拒绝"})
        else:
            checks.append({"name": "外键约束", "passed": False, "detail": "未拒绝无效外键"})

        enroll_student(db_path, 1, 1)
        try:
            enroll_student(db_path, 1, 1)
        except DuplicateEnrollmentError:
            checks.append({"name": "重复选课防护", "passed": True, "detail": "重复请求被业务层拒绝"})
        else:
            checks.append({"name": "重复选课防护", "passed": False, "detail": "重复请求未被拒绝"})

        try:
            enroll_student(db_path, 2, 1)
        except CapacityExceededError:
            checks.append({"name": "容量限制", "passed": True, "detail": "满班后新选课被拒绝"})
        else:
            checks.append({"name": "容量限制", "passed": False, "detail": "发生超容量选课"})

        with get_connection(db_path) as connection:
            before = connection.execute("SELECT COUNT(*) FROM Enrollments").fetchone()[0]
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("DELETE FROM Enrollments")
                raise RuntimeError("故意触发回滚")
            except RuntimeError:
                connection.rollback()
            after = connection.execute("SELECT COUNT(*) FROM Enrollments").fetchone()[0]
        checks.append({"name": "事务回滚", "passed": before == after == 1, "detail": f"回滚前后记录数均为 {after}"})

        concurrent_db = Path(temp_dir) / "concurrent.db"
        prepare_database(concurrent_db)
        barrier = threading.Barrier(2)
        outcomes: list[str] = []

        def attempt(student_id: int) -> None:
            barrier.wait()
            try:
                enroll_student(concurrent_db, student_id, 1)
                outcomes.append("success")
            except CapacityExceededError:
                outcomes.append("full")

        threads = [threading.Thread(target=attempt, args=(student_id,)) for student_id in (1, 2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        with get_connection(concurrent_db) as connection:
            final_count = connection.execute("SELECT COUNT(*) FROM Enrollments").fetchone()[0]
        concurrent_ok = sorted(outcomes) == ["full", "success"] and final_count == 1
        checks.append({"name": "并发容量安全", "passed": concurrent_ok, "detail": f"结果={sorted(outcomes)}，最终人数={final_count}"})

    return {
        "status": "actual",
        "executed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "passed": sum(bool(check["passed"]) for check in checks),
        "total": len(checks),
        "checks": checks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="运行约束与事务正确性实验")
    parser.add_argument("--output", default="outputs/constraint_results.json")
    args = parser.parse_args()
    result = run_checks()
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["passed"] != result["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

