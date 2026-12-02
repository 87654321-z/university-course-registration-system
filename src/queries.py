from __future__ import annotations

from pathlib import Path

import pandas as pd

from .db import get_connection


def read_frame(db_path: str | Path, sql: str, params: tuple = ()) -> pd.DataFrame:
    with get_connection(db_path) as connection:
        return pd.read_sql_query(sql, connection, params=params)


def list_table(db_path: str | Path, table: str) -> pd.DataFrame:
    allowed = {"Students", "Instructors", "Courses", "Sections", "Enrollments"}
    if table not in allowed:
        raise ValueError("不允许的表名")
    return read_frame(db_path, f"SELECT * FROM {table} ORDER BY 1")


def section_overview(db_path: str | Path, term: str | None = None) -> pd.DataFrame:
    where = "WHERE s.term = ?" if term else ""
    params = (term,) if term else ()
    return read_frame(
        db_path,
        f"""
        SELECT s.section_id AS 班次ID, c.course_code AS 课程代码, c.title AS 课程名称,
               s.term AS 学期, s.section_no AS 班号, i.name AS 教师,
               s.schedule AS 上课时间, s.room AS 教室, s.capacity AS 容量,
               COUNT(e.enrollment_id) AS 已选人数,
               s.capacity - COUNT(e.enrollment_id) AS 剩余名额
        FROM Sections s
        JOIN Courses c ON c.course_id = s.course_id
        JOIN Instructors i ON i.instructor_id = s.instructor_id
        LEFT JOIN Enrollments e ON e.section_id = s.section_id
        {where}
        GROUP BY s.section_id
        ORDER BY s.term DESC, c.course_code, s.section_no
        """,
        params,
    )


def student_schedule(db_path: str | Path, student_id: int) -> pd.DataFrame:
    return read_frame(
        db_path,
        """
        SELECT c.course_code AS 课程代码, c.title AS 课程名称, c.credits AS 学分,
               s.term AS 学期, s.section_no AS 班号, i.name AS 教师,
               s.schedule AS 上课时间, s.room AS 教室, e.enrolled_at AS 选课时间
        FROM Enrollments e
        JOIN Sections s ON s.section_id = e.section_id
        JOIN Courses c ON c.course_id = s.course_id
        JOIN Instructors i ON i.instructor_id = s.instructor_id
        WHERE e.student_id = ?
        ORDER BY s.term DESC, c.course_code
        """,
        (int(student_id),),
    )


def dashboard_data(db_path: str | Path) -> tuple[dict[str, int], pd.DataFrame, pd.DataFrame]:
    with get_connection(db_path) as connection:
        metrics = {
            "学生": connection.execute("SELECT COUNT(*) FROM Students").fetchone()[0],
            "教师": connection.execute("SELECT COUNT(*) FROM Instructors").fetchone()[0],
            "课程": connection.execute("SELECT COUNT(*) FROM Courses").fetchone()[0],
            "开课班次": connection.execute("SELECT COUNT(*) FROM Sections").fetchone()[0],
            "选课记录": connection.execute("SELECT COUNT(*) FROM Enrollments").fetchone()[0],
        }
    popular = read_frame(
        db_path,
        """SELECT c.course_code || ' ' || c.title AS 课程, COUNT(e.enrollment_id) AS 选课人次
           FROM Courses c
           JOIN Sections s ON s.course_id = c.course_id
           LEFT JOIN Enrollments e ON e.section_id = s.section_id
           GROUP BY c.course_id ORDER BY 选课人次 DESC LIMIT 10""",
    )
    departments = read_frame(
        db_path,
        """SELECT department AS 院系, COUNT(*) AS 课程数
           FROM Courses GROUP BY department ORDER BY 课程数 DESC""",
    )
    return metrics, popular, departments
