from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from .db import get_connection


class BusinessRuleError(ValueError):
    """用户操作违反业务规则。"""


class NotFoundError(BusinessRuleError):
    """目标记录不存在。"""


class DuplicateEnrollmentError(BusinessRuleError):
    """学生已经选择该班次。"""


class CapacityExceededError(BusinessRuleError):
    """班次容量已满。"""


def _execute_insert(db_path: str | Path, sql: str, params: tuple[Any, ...]) -> int:
    try:
        with get_connection(db_path) as connection:
            cursor = connection.execute(sql, params)
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise BusinessRuleError(f"数据不符合约束：{exc}") from exc


def add_student(db_path: str | Path, student_no: str, name: str, major: str, year: int, email: str) -> int:
    return _execute_insert(
        db_path,
        "INSERT INTO Students(student_no, name, major, year, email) VALUES (?, ?, ?, ?, ?)",
        (student_no.strip(), name.strip(), major.strip(), int(year), email.strip()),
    )


def add_instructor(db_path: str | Path, employee_no: str, name: str, department: str, email: str) -> int:
    return _execute_insert(
        db_path,
        "INSERT INTO Instructors(employee_no, name, department, email) VALUES (?, ?, ?, ?)",
        (employee_no.strip(), name.strip(), department.strip(), email.strip()),
    )


def add_course(db_path: str | Path, course_code: str, title: str, credits: int, department: str) -> int:
    return _execute_insert(
        db_path,
        "INSERT INTO Courses(course_code, title, credits, department) VALUES (?, ?, ?, ?)",
        (course_code.strip().upper(), title.strip(), int(credits), department.strip()),
    )


def add_section(
    db_path: str | Path,
    course_id: int,
    instructor_id: int,
    term: str,
    section_no: str,
    capacity: int,
    schedule: str,
    room: str,
) -> int:
    return _execute_insert(
        db_path,
        """INSERT INTO Sections(course_id, instructor_id, term, section_no, capacity, schedule, room)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (int(course_id), int(instructor_id), term.strip(), section_no.strip(), int(capacity), schedule.strip(), room.strip()),
    )


def update_record(db_path: str | Path, table: str, record_id: int, values: dict[str, Any]) -> None:
    allowed = {
        "Students": ("student_id", {"student_no", "name", "major", "year", "email"}),
        "Instructors": ("instructor_id", {"employee_no", "name", "department", "email"}),
        "Courses": ("course_id", {"course_code", "title", "credits", "department"}),
        "Sections": ("section_id", {"course_id", "instructor_id", "term", "section_no", "capacity", "schedule", "room"}),
    }
    if table not in allowed or not values or not set(values).issubset(allowed[table][1]):
        raise ValueError("不允许的更新操作")
    id_column = allowed[table][0]
    assignments = ", ".join(f"{column} = ?" for column in values)
    params = tuple(values.values()) + (int(record_id),)
    connection = get_connection(db_path)
    connection.isolation_level = None
    try:
        connection.execute("BEGIN IMMEDIATE")
        if table == "Sections" and "capacity" in values:
            enrolled = connection.execute(
                "SELECT COUNT(*) FROM Enrollments WHERE section_id = ?", (int(record_id),)
            ).fetchone()[0]
            if int(values["capacity"]) < enrolled:
                raise BusinessRuleError(f"容量不能小于当前已选人数（{enrolled} 人）")
        cursor = connection.execute(
            f"UPDATE {table} SET {assignments} WHERE {id_column} = ?", params
        )
        if cursor.rowcount == 0:
            raise NotFoundError("记录不存在")
        connection.commit()
    except sqlite3.IntegrityError as exc:
        if connection.in_transaction:
            connection.rollback()
        raise BusinessRuleError(f"数据不符合约束：{exc}") from exc
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


def delete_record(db_path: str | Path, table: str, record_id: int) -> None:
    allowed = {
        "Students": "student_id",
        "Instructors": "instructor_id",
        "Courses": "course_id",
        "Sections": "section_id",
    }
    if table not in allowed:
        raise ValueError("不允许的删除操作")
    try:
        with get_connection(db_path) as connection:
            cursor = connection.execute(
                f"DELETE FROM {table} WHERE {allowed[table]} = ?", (int(record_id),)
            )
            if cursor.rowcount == 0:
                raise NotFoundError("记录不存在")
    except sqlite3.IntegrityError as exc:
        raise BusinessRuleError("该记录仍被其他数据引用，暂时不能删除") from exc


def enroll_student(db_path: str | Path, student_id: int, section_id: int) -> int:
    """在一个立即写事务中检查重复、容量并选课，避免并发超卖。"""
    connection = get_connection(db_path)
    connection.isolation_level = None
    try:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
            "SELECT 1 FROM Students WHERE student_id = ?", (int(student_id),)
        ).fetchone() is None:
            raise NotFoundError("学生不存在")

        section = connection.execute(
            "SELECT capacity FROM Sections WHERE section_id = ?", (int(section_id),)
        ).fetchone()
        if section is None:
            raise NotFoundError("开课班次不存在")

        if connection.execute(
            "SELECT 1 FROM Enrollments WHERE student_id = ? AND section_id = ?",
            (int(student_id), int(section_id)),
        ).fetchone():
            raise DuplicateEnrollmentError("不能重复选择同一班次")

        enrolled_count = connection.execute(
            "SELECT COUNT(*) FROM Enrollments WHERE section_id = ?", (int(section_id),)
        ).fetchone()[0]
        if enrolled_count >= section["capacity"]:
            raise CapacityExceededError("该班次人数已满")

        cursor = connection.execute(
            "INSERT INTO Enrollments(student_id, section_id) VALUES (?, ?)",
            (int(student_id), int(section_id)),
        )
        connection.commit()
        return int(cursor.lastrowid)
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


def drop_enrollment(db_path: str | Path, student_id: int, section_id: int) -> None:
    connection = get_connection(db_path)
    connection.isolation_level = None
    try:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            "DELETE FROM Enrollments WHERE student_id = ? AND section_id = ?",
            (int(student_id), int(section_id)),
        )
        if cursor.rowcount == 0:
            raise NotFoundError("没有找到对应的选课记录")
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()

