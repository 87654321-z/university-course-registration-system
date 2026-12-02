from __future__ import annotations

import argparse
import random
from pathlib import Path

from src.db import get_connection, initialize_database, resolve_db_path, table_counts

SURNAMES = ["王", "李", "张", "刘", "陈", "杨", "黄", "赵", "周", "吴", "徐", "孙", "胡", "朱", "高"]
GIVEN_NAMES = ["子涵", "宇轩", "欣怡", "俊杰", "思远", "雨桐", "嘉豪", "梦瑶", "浩然", "诗涵", "博文", "佳琪"]
DEPARTMENTS = ["计算机学院", "数学学院", "管理学院", "外国语学院", "电子工程学院"]
MAJORS = ["计算机科学", "软件工程", "数据科学", "信息管理", "电子信息", "应用数学"]
COURSE_WORDS = ["数据库系统", "程序设计", "数据结构", "人工智能", "计算机网络", "操作系统", "软件工程", "离散数学", "机器学习", "信息检索"]
SCHEDULES = ["周一 08:00-09:40", "周一 14:00-15:40", "周二 10:00-11:40", "周三 14:00-15:40", "周四 08:00-09:40", "周五 10:00-11:40"]


def generate_data(
    db_path: str | Path,
    students: int = 600,
    instructors: int = 40,
    courses: int = 50,
    sections: int = 100,
    enrollments: int = 4000,
    seed: int = 20261202,
    reset: bool = False,
) -> dict[str, int]:
    rng = random.Random(seed)
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        if reset:
            for table in ["Enrollments", "Sections", "Courses", "Instructors", "Students"]:
                connection.execute(f"DELETE FROM {table}")
            connection.execute("DELETE FROM sqlite_sequence")

        existing = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ["Students", "Instructors", "Courses", "Sections", "Enrollments"]
        }
        if any(existing.values()):
            raise RuntimeError("数据库已有数据；如需重建，请添加 --reset")

        connection.executemany(
            "INSERT INTO Students(student_no, name, major, year, email) VALUES (?, ?, ?, ?, ?)",
            [
                (f"S{20260000 + i:08d}", rng.choice(SURNAMES) + rng.choice(GIVEN_NAMES), rng.choice(MAJORS), rng.randint(1, 4), f"student{i:04d}@university.edu.cn")
                for i in range(1, students + 1)
            ],
        )
        connection.executemany(
            "INSERT INTO Instructors(employee_no, name, department, email) VALUES (?, ?, ?, ?)",
            [
                (f"T{i:04d}", rng.choice(SURNAMES) + rng.choice(GIVEN_NAMES), DEPARTMENTS[(i - 1) % len(DEPARTMENTS)], f"teacher{i:03d}@university.edu.cn")
                for i in range(1, instructors + 1)
            ],
        )
        connection.executemany(
            "INSERT INTO Courses(course_code, title, credits, department) VALUES (?, ?, ?, ?)",
            [
                (f"CS{i:03d}", f"{COURSE_WORDS[(i - 1) % len(COURSE_WORDS)]}{(i - 1) // len(COURSE_WORDS) + 1}", rng.randint(2, 4), DEPARTMENTS[(i - 1) % len(DEPARTMENTS)])
                for i in range(1, courses + 1)
            ],
        )
        section_rows = []
        for i in range(1, sections + 1):
            course_id = (i - 1) % courses + 1
            occurrence = (i - 1) // courses + 1
            section_rows.append((course_id, (i - 1) % instructors + 1, "2026-2027-1", f"{occurrence:02d}", 60, rng.choice(SCHEDULES), f"教学楼{chr(65 + i % 4)}{100 + i % 30}"))
        connection.executemany(
            """INSERT INTO Sections(course_id, instructor_id, term, section_no, capacity, schedule, room)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            section_rows,
        )

        pairs: set[tuple[int, int]] = set()
        section_counts = {section_id: 0 for section_id in range(1, sections + 1)}
        attempts = 0
        max_possible = min(enrollments, sections * 60, students * sections)
        while len(pairs) < max_possible and attempts < max_possible * 30:
            attempts += 1
            pair = (rng.randint(1, students), rng.randint(1, sections))
            if pair in pairs or section_counts[pair[1]] >= 60:
                continue
            pairs.add(pair)
            section_counts[pair[1]] += 1
        connection.executemany(
            "INSERT INTO Enrollments(student_id, section_id) VALUES (?, ?)", sorted(pairs)
        )
    return table_counts(db_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="生成可重复的课程选课样例数据")
    parser.add_argument("--db", default=None, help="SQLite 数据库路径")
    parser.add_argument("--students", type=int, default=600)
    parser.add_argument("--instructors", type=int, default=40)
    parser.add_argument("--courses", type=int, default=50)
    parser.add_argument("--sections", type=int, default=100)
    parser.add_argument("--enrollments", type=int, default=4000)
    parser.add_argument("--seed", type=int, default=20261202)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    path = resolve_db_path(args.db)
    counts = generate_data(path, args.students, args.instructors, args.courses, args.sections, args.enrollments, args.seed, args.reset)
    print(f"样例数据库已生成：{path}")
    for table, count in counts.items():
        print(f"  {table}: {count}")


if __name__ == "__main__":
    main()

