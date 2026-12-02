from __future__ import annotations

import sqlite3
import threading

import pytest

from src.db import get_connection, initialize_database
from src.services import CapacityExceededError, DuplicateEnrollmentError, drop_enrollment, enroll_student


@pytest.fixture()
def database(tmp_path):
    path = tmp_path / "test.db"
    initialize_database(path)
    with get_connection(path) as connection:
        connection.executemany(
            "INSERT INTO Students(student_no,name,major,year,email) VALUES(?,?,?,?,?)",
            [("S1", "甲", "计算机", 1, "a@test.edu"), ("S2", "乙", "计算机", 1, "b@test.edu")],
        )
        connection.execute("INSERT INTO Instructors(employee_no,name,department,email) VALUES('T1','教师','计算机','t@test.edu')")
        connection.execute("INSERT INTO Courses(course_code,title,credits,department) VALUES('C1','数据库',3,'计算机')")
        connection.execute("INSERT INTO Sections(course_id,instructor_id,term,section_no,capacity,schedule,room) VALUES(1,1,'2026-1','01',1,'周一','A101')")
    return path


def test_enroll_duplicate_capacity_and_drop(database):
    enroll_student(database, 1, 1)
    with pytest.raises(DuplicateEnrollmentError):
        enroll_student(database, 1, 1)
    with pytest.raises(CapacityExceededError):
        enroll_student(database, 2, 1)
    drop_enrollment(database, 1, 1)
    enroll_student(database, 2, 1)
    with get_connection(database) as connection:
        assert connection.execute("SELECT student_id FROM Enrollments").fetchone()[0] == 2


def test_concurrent_enrollment_never_exceeds_capacity(database):
    barrier = threading.Barrier(2)
    outcomes = []

    def run(student_id):
        barrier.wait()
        try:
            enroll_student(database, student_id, 1)
            outcomes.append("success")
        except CapacityExceededError:
            outcomes.append("full")

    threads = [threading.Thread(target=run, args=(student_id,)) for student_id in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["full", "success"]
    with get_connection(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM Enrollments").fetchone()[0] == 1


def test_foreign_key_and_transaction_rollback(database):
    with pytest.raises(sqlite3.IntegrityError):
        with get_connection(database) as connection:
            connection.execute("INSERT INTO Enrollments(student_id,section_id) VALUES(999,1)")
    connection = get_connection(database)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("INSERT INTO Enrollments(student_id,section_id) VALUES(1,1)")
        connection.rollback()
        assert connection.execute("SELECT COUNT(*) FROM Enrollments").fetchone()[0] == 0
    finally:
        connection.close()

