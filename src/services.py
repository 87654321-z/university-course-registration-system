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


REQUIRED_TEXT_FIELDS: dict[str, dict[str, str]] = {
    "Students": {"student_no": "学号", "name": "姓名", "major": "专业", "email": "邮箱"},
    "Instructors": {"employee_no": "工号", "name": "姓名", "department": "院系", "email": "邮箱"},
    "Courses": {"course_code": "课程代码", "title": "课程名称", "department": "开课院系"},
    "Sections": {"term": "学期", "section_no": "班号", "schedule": "上课时间", "room": "教室"},
}


def _clean_values(table: str, values: dict[str, Any]) -> dict[str, Any]:
    """去除文本首尾空白，并拒绝必填字段的空字符串。"""
    cleaned = dict(values)
    for column, label in REQUIRED_TEXT_FIELDS.get(table, {}).items():
        if column not in cleaned:
            continue
        value = cleaned[column]
        if not isinstance(value, str) or not value.strip():
            raise BusinessRuleError(f"{label}不能为空")
        cleaned[column] = value.strip()
    if table == "Courses" and "course_code" in cleaned:
        cleaned["course_code"] = str(cleaned["course_code"]).upper()
    return cleaned


def _friendly_integrity_error(exc: sqlite3.IntegrityError) -> BusinessRuleError:
    """将 SQLite 技术错误转换成稳定、可操作的中文提示。"""
    detail = str(exc)
    messages = {
        "Students.student_no": "该学号已存在，请更换学号",
        "Students.email": "该学生邮箱已存在，请更换邮箱",
        "Instructors.employee_no": "该教师工号已存在，请更换工号",
        "Instructors.email": "该教师邮箱已存在，请更换邮箱",
        "Courses.course_code": "该课程代码已存在，请更换课程代码",
        "Sections.course_id, Sections.term, Sections.section_no": "同一课程、学期和班号的开课班次已存在",
        "Enrollments.student_id, Enrollments.section_id": "不能重复选择同一班次",
    }
    for marker, message in messages.items():
        if marker in detail:
            return BusinessRuleError(message)
    if "FOREIGN KEY constraint failed" in detail:
        return BusinessRuleError("关联的学生、教师、课程或班次不存在")
    if "CHECK constraint failed" in detail:
        return BusinessRuleError("年级、学分或容量超出允许范围")
    return BusinessRuleError("数据不符合数据库约束，请检查后重试")


def _execute_insert(db_path: str | Path, sql: str, params: tuple[Any, ...]) -> int:
    try:
        with get_connection(db_path) as connection:
            cursor = connection.execute(sql, params)
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise _friendly_integrity_error(exc) from exc


def add_student(db_path: str | Path, student_no: str, name: str, major: str, year: int, email: str) -> int:
    values = _clean_values("Students", {
        "student_no": student_no, "name": name, "major": major, "email": email,
    })
    return _execute_insert(
        db_path,
        "INSERT INTO Students(student_no, name, major, year, email) VALUES (?, ?, ?, ?, ?)",
        (values["student_no"], values["name"], values["major"], int(year), values["email"]),
    )


def add_instructor(db_path: str | Path, employee_no: str, name: str, department: str, email: str) -> int:
    values = _clean_values("Instructors", {
        "employee_no": employee_no, "name": name, "department": department, "email": email,
    })
    return _execute_insert(
        db_path,
        "INSERT INTO Instructors(employee_no, name, department, email) VALUES (?, ?, ?, ?)",
        (values["employee_no"], values["name"], values["department"], values["email"]),
    )


def add_course(db_path: str | Path, course_code: str, title: str, credits: int, department: str) -> int:
    values = _clean_values("Courses", {
        "course_code": course_code, "title": title, "department": department,
    })
    return _execute_insert(
        db_path,
        "INSERT INTO Courses(course_code, title, credits, department) VALUES (?, ?, ?, ?)",
        (values["course_code"], values["title"], int(credits), values["department"]),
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
    values = _clean_values("Sections", {
        "term": term, "section_no": section_no, "schedule": schedule, "room": room,
    })
    return _execute_insert(
        db_path,
        """INSERT INTO Sections(course_id, instructor_id, term, section_no, capacity, schedule, room)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (int(course_id), int(instructor_id), values["term"], values["section_no"], int(capacity), values["schedule"], values["room"]),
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
    cleaned_values = _clean_values(table, values)
    id_column = allowed[table][0]
    assignments = ", ".join(f"{column} = ?" for column in cleaned_values)
    params = tuple(cleaned_values.values()) + (int(record_id),)
    connection = get_connection(db_path)
    connection.isolation_level = None
    try:
        connection.execute("BEGIN IMMEDIATE")
        if table == "Sections" and "capacity" in cleaned_values:
            enrolled = connection.execute(
                "SELECT COUNT(*) FROM Enrollments WHERE section_id = ?", (int(record_id),)
            ).fetchone()[0]
            if int(cleaned_values["capacity"]) < enrolled:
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
        raise _friendly_integrity_error(exc) from exc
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

