from __future__ import annotations

import pytest

from src.db import get_connection, initialize_database, table_counts
from src.queries import dashboard_data, section_overview
from src.services import (
    BusinessRuleError,
    add_course,
    add_instructor,
    add_section,
    add_student,
    delete_record,
    enroll_student,
    update_record,
)


@pytest.fixture()
def populated(tmp_path):
    path = tmp_path / "rules.db"
    initialize_database(path)
    students = [
        add_student(path, f"S{index}", f"学生{index}", "计算机科学", 2, f"s{index}@test.edu")
        for index in range(1, 4)
    ]
    instructor_id = add_instructor(path, "T900", "王老师", "计算机学院", "t900@test.edu")
    course_id = add_course(path, "cs900", "数据库原理", 3, "计算机学院")
    section_id = add_section(path, course_id, instructor_id, "2026-2027-1", "01", 2, "周二 10:00-11:40", "教学楼A201")
    return path, students, course_id, section_id


def test_capacity_cannot_shrink_below_enrolled(populated):
    path, students, course_id, section_id = populated
    enroll_student(path, students[0], section_id)
    enroll_student(path, students[1], section_id)

    with pytest.raises(BusinessRuleError) as error:
        update_record(path, "Sections", section_id, {"capacity": 1})
    assert "容量不能小于当前已选人数" in str(error.value)

    with get_connection(path) as connection:
        capacity = connection.execute("SELECT capacity FROM Sections WHERE section_id = ?", (section_id,)).fetchone()[0]
    assert capacity == 2

    update_record(path, "Sections", section_id, {"capacity": 3})
    with get_connection(path) as connection:
        assert connection.execute("SELECT capacity FROM Sections WHERE section_id = ?", (section_id,)).fetchone()[0] == 3


def test_unique_and_reference_errors_are_friendly(populated):
    path, students, course_id, section_id = populated

    with pytest.raises(BusinessRuleError) as duplicate:
        add_student(path, "S1", "重复学号", "软件工程", 1, "unique@test.edu")
    assert str(duplicate.value) == "该学号已存在，请更换学号"
    assert "UNIQUE" not in str(duplicate.value)

    with pytest.raises(BusinessRuleError) as duplicate_email:
        add_student(path, "S999", "重复邮箱", "软件工程", 1, "s1@test.edu")
    assert str(duplicate_email.value) == "该学生邮箱已存在，请更换邮箱"
    assert "constraint" not in str(duplicate_email.value).lower()

    with pytest.raises(BusinessRuleError) as referenced:
        delete_record(path, "Courses", course_id)
    assert "仍被其他数据引用" in str(referenced.value)

    with get_connection(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM Courses").fetchone()[0] == 1


def test_required_text_fields_reject_blank_values(populated):
    path, students, course_id, section_id = populated

    with pytest.raises(BusinessRuleError, match="学号不能为空"):
        add_student(path, "   ", "测试学生", "软件工程", 1, "blank@test.edu")
    with pytest.raises(BusinessRuleError, match="课程名称不能为空"):
        add_course(path, "CS999", "  ", 3, "计算机学院")
    with pytest.raises(BusinessRuleError, match="姓名不能为空"):
        update_record(path, "Students", students[0], {"name": "  "})

    with get_connection(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM Students").fetchone()[0] == 3
        assert connection.execute("SELECT COUNT(*) FROM Courses").fetchone()[0] == 1
        assert connection.execute("SELECT name FROM Students WHERE student_id = ?", (students[0],)).fetchone()[0] == "学生1"


def test_delete_student_cascades_enrollments(populated):
    path, students, course_id, section_id = populated
    enroll_student(path, students[0], section_id)
    delete_record(path, "Students", students[0])
    assert table_counts(path)["Enrollments"] == 0
    assert table_counts(path)["Students"] == 2


def test_empty_database_queries_are_safe(tmp_path):
    path = tmp_path / "empty.db"
    initialize_database(path)

    counts = table_counts(path)
    assert set(counts.values()) == {0}

    metrics, popular, departments = dashboard_data(path)
    assert metrics["学生"] == 0 and metrics["选课记录"] == 0
    assert popular.empty and departments.empty

    assert section_overview(path).empty
