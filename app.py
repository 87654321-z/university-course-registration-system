from __future__ import annotations

import os
import threading
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # Streamlit 在后台线程渲染，必须使用非交互后端
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from scripts.generate_data import generate_data
from src.db import DEFAULT_DB_PATH, initialize_database, resolve_db_path, table_counts
from src.queries import dashboard_data, list_table, read_frame, section_overview, student_schedule
from src.services import (
    BusinessRuleError,
    add_course,
    add_instructor,
    add_section,
    add_student,
    delete_record,
    drop_enrollment,
    enroll_student,
    update_record,
)

st.set_page_config(page_title="大学课程选课系统", page_icon="🎓", layout="wide")
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

DB_PATH = resolve_db_path(os.getenv("UNIVERSITY_DB_PATH", str(DEFAULT_DB_PATH)))
initialize_database(DB_PATH)


@st.cache_resource
def database_seed_lock() -> threading.Lock:
    """同一进程内只允许一个会话初始化云端演示数据。"""
    return threading.Lock()


def ensure_demo_data() -> None:
    """数据库为空时自动生成固定演示数据，便于本地与云端直接打开。"""
    if os.getenv("UNIVERSITY_SKIP_AUTO_SEED") == "1":
        return
    with database_seed_lock():
        if not any(table_counts(DB_PATH).values()):
            generate_data(DB_PATH, reset=False)


ensure_demo_data()

TABLE_COLUMN_LABELS = {
    "Students": {
        "student_id": "学生ID", "student_no": "学号", "name": "姓名",
        "major": "专业", "year": "年级", "email": "邮箱",
    },
    "Instructors": {
        "instructor_id": "教师ID", "employee_no": "工号", "name": "姓名",
        "department": "院系", "email": "邮箱",
    },
    "Courses": {
        "course_id": "课程ID", "course_code": "课程代码", "title": "课程名称",
        "credits": "学分", "department": "开课院系",
    },
}


def show_result(action) -> None:
    """执行操作：失败时显示中文错误，成功时写入一次性提示后刷新页面。"""
    try:
        action()
    except BusinessRuleError as exc:
        st.error(str(exc))
    except Exception as exc:  # UI 边界统一显示友好错误
        st.error(f"操作失败：{exc}")
    else:
        # st.rerun() 会丢弃当次渲染内容，因此把提示存入会话状态，刷新后再显示。
        st.session_state["操作提示"] = "操作成功"
        st.rerun()


def render_flash() -> None:
    message = st.session_state.pop("操作提示", None)
    if message:
        st.success(message)


def record_options(frame: pd.DataFrame, id_col: str, label_cols: list[str]) -> dict[str, int]:
    return {
        " | ".join(str(row[column]) for column in label_cols): int(row[id_col])
        for _, row in frame.iterrows()
    }


def localized_table(frame: pd.DataFrame, table: str) -> pd.DataFrame:
    """仅转换展示列名，底层数据库字段保持英文。"""
    return frame.rename(columns=TABLE_COLUMN_LABELS.get(table, {}))


def dashboard_page() -> None:
    st.header("统计仪表板")
    metrics, popular, departments = dashboard_data(DB_PATH)
    columns = st.columns(len(metrics))
    for column, (label, value) in zip(columns, metrics.items()):
        column.metric(label, value)

    left, right = st.columns(2)
    with left:
        st.subheader("热门课程（前10名）")
        if popular.empty:
            st.info("暂无选课数据")
        else:
            figure, axis = plt.subplots(figsize=(8, 4.5))
            chart = popular.sort_values("选课人次")
            axis.barh(chart["课程"], chart["选课人次"], color="#2878B5")
            axis.set_xlabel("选课人次")
            figure.tight_layout()
            st.pyplot(figure)
            plt.close(figure)
    with right:
        st.subheader("院系课程分布")
        if departments.empty:
            st.info("暂无课程数据")
        else:
            figure, axis = plt.subplots(figsize=(8, 4.5))
            axis.bar(departments["院系"], departments["课程数"], color="#59A14F")
            axis.set_ylabel("课程数")
            axis.tick_params(axis="x", rotation=25)
            figure.tight_layout()
            st.pyplot(figure)
            plt.close(figure)


def students_page() -> None:
    st.header("学生管理")
    add_tab, edit_tab, list_tab = st.tabs(["新增学生", "修改或删除", "学生列表"])
    with add_tab:
        with st.form("新增学生表单", clear_on_submit=True):
            student_no = st.text_input("学号")
            name = st.text_input("姓名")
            major = st.text_input("专业")
            year = st.number_input("年级", 1, 8, 1)
            email = st.text_input("邮箱")
            if st.form_submit_button("保存学生", type="primary"):
                show_result(lambda: add_student(DB_PATH, student_no, name, major, year, email))
    with edit_tab:
        frame = list_table(DB_PATH, "Students")
        options = record_options(frame, "student_id", ["student_no", "name"])
        if not options:
            st.info("暂无学生")
        else:
            selected = st.selectbox("选择学生", options)
            row = frame.loc[frame["student_id"] == options[selected]].iloc[0]
            with st.form("修改学生表单"):
                no = st.text_input("学号", str(row["student_no"]))
                name = st.text_input("姓名", str(row["name"]))
                major = st.text_input("专业", str(row["major"]))
                year = st.number_input("年级", 1, 8, int(row["year"]))
                email = st.text_input("邮箱", str(row["email"]))
                if st.form_submit_button("保存修改", type="primary"):
                    show_result(lambda: update_record(DB_PATH, "Students", options[selected], {
                        "student_no": no, "name": name, "major": major, "year": year, "email": email
                    }))
            if st.button("删除学生", type="secondary"):
                show_result(lambda: delete_record(DB_PATH, "Students", options[selected]))
    with list_tab:
        st.dataframe(localized_table(list_table(DB_PATH, "Students"), "Students"), width="stretch", hide_index=True)


def instructors_page() -> None:
    st.header("教师管理")
    add_tab, edit_tab, list_tab = st.tabs(["新增教师", "修改或删除", "教师列表"])
    with add_tab:
        with st.form("新增教师表单", clear_on_submit=True):
            employee_no = st.text_input("工号")
            name = st.text_input("姓名")
            department = st.text_input("院系")
            email = st.text_input("邮箱")
            if st.form_submit_button("保存教师", type="primary"):
                show_result(lambda: add_instructor(DB_PATH, employee_no, name, department, email))
    with edit_tab:
        frame = list_table(DB_PATH, "Instructors")
        options = record_options(frame, "instructor_id", ["employee_no", "name"])
        if not options:
            st.info("暂无教师")
        else:
            selected = st.selectbox("选择教师", options)
            row = frame.loc[frame["instructor_id"] == options[selected]].iloc[0]
            with st.form("修改教师表单"):
                employee_no = st.text_input("工号", str(row["employee_no"]))
                name = st.text_input("姓名", str(row["name"]))
                department = st.text_input("院系", str(row["department"]))
                email = st.text_input("邮箱", str(row["email"]))
                if st.form_submit_button("保存修改", type="primary"):
                    show_result(lambda: update_record(DB_PATH, "Instructors", options[selected], {
                        "employee_no": employee_no, "name": name, "department": department, "email": email
                    }))
            if st.button("删除教师"):
                show_result(lambda: delete_record(DB_PATH, "Instructors", options[selected]))
    with list_tab:
        st.dataframe(localized_table(list_table(DB_PATH, "Instructors"), "Instructors"), width="stretch", hide_index=True)


def courses_page() -> None:
    st.header("课程管理")
    add_tab, edit_tab, list_tab = st.tabs(["新增课程", "修改或删除", "课程列表"])
    with add_tab:
        with st.form("新增课程表单", clear_on_submit=True):
            code = st.text_input("课程代码")
            title = st.text_input("课程名称")
            credits = st.number_input("学分", 1, 10, 3)
            department = st.text_input("开课院系")
            if st.form_submit_button("保存课程", type="primary"):
                show_result(lambda: add_course(DB_PATH, code, title, credits, department))
    with edit_tab:
        frame = list_table(DB_PATH, "Courses")
        options = record_options(frame, "course_id", ["course_code", "title"])
        if not options:
            st.info("暂无课程")
        else:
            selected = st.selectbox("选择课程", options)
            row = frame.loc[frame["course_id"] == options[selected]].iloc[0]
            with st.form("修改课程表单"):
                code = st.text_input("课程代码", str(row["course_code"]))
                title = st.text_input("课程名称", str(row["title"]))
                credits = st.number_input("学分", 1, 10, int(row["credits"]))
                department = st.text_input("开课院系", str(row["department"]))
                if st.form_submit_button("保存修改", type="primary"):
                    show_result(lambda: update_record(DB_PATH, "Courses", options[selected], {
                        "course_code": code.upper(), "title": title, "credits": credits, "department": department
                    }))
            if st.button("删除课程"):
                show_result(lambda: delete_record(DB_PATH, "Courses", options[selected]))
    with list_tab:
        st.dataframe(localized_table(list_table(DB_PATH, "Courses"), "Courses"), width="stretch", hide_index=True)


def sections_page() -> None:
    st.header("开课班次管理")
    courses = list_table(DB_PATH, "Courses")
    instructors = list_table(DB_PATH, "Instructors")
    course_options = record_options(courses, "course_id", ["course_code", "title"])
    instructor_options = record_options(instructors, "instructor_id", ["employee_no", "name"])
    add_tab, edit_tab, list_tab = st.tabs(["新增班次", "修改或删除", "班次列表"])
    with add_tab:
        if not course_options or not instructor_options:
            st.warning("请先添加课程和教师")
        else:
            with st.form("新增班次表单", clear_on_submit=True):
                course = st.selectbox("课程", course_options)
                instructor = st.selectbox("教师", instructor_options)
                term = st.text_input("学期", "2026-2027-1")
                section_no = st.text_input("班号", "01")
                capacity = st.number_input("容量", 1, 1000, 40)
                schedule = st.text_input("上课时间", "周一 08:00-09:40")
                room = st.text_input("教室", "教学楼A101")
                if st.form_submit_button("保存班次", type="primary"):
                    show_result(lambda: add_section(
                        DB_PATH, course_options[course], instructor_options[instructor], term,
                        section_no, capacity, schedule, room
                    ))
    with edit_tab:
        frame = list_table(DB_PATH, "Sections")
        options = {f"班次 {int(row.section_id)} | {row.term} | {row.section_no}": int(row.section_id)
                   for _, row in frame.iterrows()}
        if not options or not course_options or not instructor_options:
            st.info("暂无可修改班次")
        else:
            selected = st.selectbox("选择班次", options)
            row = frame.loc[frame["section_id"] == options[selected]].iloc[0]
            course_keys = list(course_options)
            instructor_keys = list(instructor_options)
            current_course = next(key for key, value in course_options.items() if value == row["course_id"])
            current_instructor = next(key for key, value in instructor_options.items() if value == row["instructor_id"])
            with st.form("修改班次表单"):
                course = st.selectbox("课程", course_keys, index=course_keys.index(current_course))
                instructor = st.selectbox("教师", instructor_keys, index=instructor_keys.index(current_instructor))
                term = st.text_input("学期", str(row["term"]))
                section_no = st.text_input("班号", str(row["section_no"]))
                capacity = st.number_input("容量", 1, 1000, int(row["capacity"]))
                schedule = st.text_input("上课时间", str(row["schedule"]))
                room = st.text_input("教室", str(row["room"]))
                if st.form_submit_button("保存修改", type="primary"):
                    show_result(lambda: update_record(DB_PATH, "Sections", options[selected], {
                        "course_id": course_options[course], "instructor_id": instructor_options[instructor],
                        "term": term, "section_no": section_no, "capacity": capacity,
                        "schedule": schedule, "room": room
                    }))
            if st.button("删除班次"):
                show_result(lambda: delete_record(DB_PATH, "Sections", options[selected]))
    with list_tab:
        st.dataframe(section_overview(DB_PATH), width="stretch", hide_index=True)


def enrollments_page() -> None:
    st.header("选课与退课")
    students = list_table(DB_PATH, "Students")
    sections = section_overview(DB_PATH)
    student_options = record_options(students, "student_id", ["student_no", "name"])
    section_options = {
        f"{row['课程代码']} {row['课程名称']} | {row['学期']} 班号{row['班号']} | 余{row['剩余名额']}": int(row["班次ID"])
        for _, row in sections.iterrows()
    }
    if not student_options or not section_options:
        st.warning("请先准备学生和开课班次数据")
        return
    selected_student = st.selectbox("学生", student_options)
    selected_student_id = student_options[selected_student]
    enroll_tab, drop_tab, schedule_tab = st.tabs(["选课", "退课", "个人课表"])
    with enroll_tab:
        selected_section = st.selectbox("开课班次", section_options, key="选课班次")
        if st.button("确认选课", type="primary"):
            show_result(lambda: enroll_student(DB_PATH, selected_student_id, section_options[selected_section]))
    with drop_tab:
        current = read_frame(
            DB_PATH,
            """SELECT s.section_id, c.course_code || ' ' || c.title || ' | ' || s.term || ' 班号' || s.section_no AS label
               FROM Enrollments e JOIN Sections s ON s.section_id=e.section_id
               JOIN Courses c ON c.course_id=s.course_id WHERE e.student_id=? ORDER BY c.course_code""",
            (selected_student_id,),
        )
        current_options = {row["label"]: int(row["section_id"]) for _, row in current.iterrows()}
        if not current_options:
            st.info("该学生暂无选课记录")
        else:
            selected_drop = st.selectbox("要退的课程", current_options)
            if st.button("确认退课"):
                show_result(lambda: drop_enrollment(DB_PATH, selected_student_id, current_options[selected_drop]))
    with schedule_tab:
        st.dataframe(student_schedule(DB_PATH, selected_student_id), width="stretch", hide_index=True)


def queries_page() -> None:
    st.header("多表查询")
    query_type = st.radio("查询类型", ["班次容量与教师", "学生课表", "院系选课统计"], horizontal=True)
    if query_type == "班次容量与教师":
        terms = read_frame(DB_PATH, "SELECT DISTINCT term FROM Sections ORDER BY term DESC")
        choices = ["全部学期"] + terms["term"].tolist()
        selected = st.selectbox("学期", choices)
        st.dataframe(section_overview(DB_PATH, None if selected == "全部学期" else selected),
                     width="stretch", hide_index=True)
    elif query_type == "学生课表":
        students = list_table(DB_PATH, "Students")
        options = record_options(students, "student_id", ["student_no", "name"])
        if options:
            student = st.selectbox("学生", options, key="查询学生")
            st.dataframe(student_schedule(DB_PATH, options[student]), width="stretch", hide_index=True)
        else:
            st.info("暂无学生")
    else:
        frame = read_frame(DB_PATH, """
            SELECT c.department AS 院系, COUNT(DISTINCT c.course_id) AS 课程数,
                   COUNT(DISTINCT s.section_id) AS 班次数, COUNT(e.enrollment_id) AS 选课人次
            FROM Courses c LEFT JOIN Sections s ON s.course_id=c.course_id
            LEFT JOIN Enrollments e ON e.section_id=s.section_id
            GROUP BY c.department ORDER BY 选课人次 DESC
        """)
        st.dataframe(frame, width="stretch", hide_index=True)


st.title("🎓 大学课程选课与数据库管理系统")
st.caption(f"当前数据库：{DB_PATH.name}")
render_flash()
page = st.sidebar.radio(
    "功能菜单",
    ["统计仪表板", "学生管理", "教师管理", "课程管理", "开课班次管理", "选课与退课", "多表查询"],
)

pages = {
    "统计仪表板": dashboard_page,
    "学生管理": students_page,
    "教师管理": instructors_page,
    "课程管理": courses_page,
    "开课班次管理": sections_page,
    "选课与退课": enrollments_page,
    "多表查询": queries_page,
}
pages[page]()

