from __future__ import annotations

from src.db import initialize_database
from src.queries import section_overview, student_schedule
from src.services import add_course, add_instructor, add_section, add_student, enroll_student, update_record


def test_crud_and_multitable_queries(tmp_path):
    path = tmp_path / "test.db"
    initialize_database(path)
    student_id = add_student(path, "S100", "张同学", "软件工程", 2, "s100@test.edu")
    instructor_id = add_instructor(path, "T100", "李老师", "计算机", "t100@test.edu")
    course_id = add_course(path, "db100", "数据库系统", 3, "计算机")
    section_id = add_section(path, course_id, instructor_id, "2026-1", "01", 40, "周一", "A101")
    update_record(path, "Students", student_id, {"major": "数据科学"})
    enroll_student(path, student_id, section_id)

    overview = section_overview(path)
    assert overview.iloc[0]["已选人数"] == 1
    assert overview.iloc[0]["剩余名额"] == 39
    schedule = student_schedule(path, student_id)
    assert schedule.iloc[0]["课程代码"] == "DB100"

