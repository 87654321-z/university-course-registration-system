"""Streamlit 中文界面冒烟测试。

两类检查：
1. 真实启动 `streamlit run app.py`，确认服务器健康检查返回 ok；
2. 使用 Streamlit 官方 AppTest 无头执行 app.py，逐页渲染并走通新增、修改、
   删除、选课、重复选课、满班、退课、中文表头、必填校验和空数据状态。

测试全程使用临时数据库，不会修改 data/university.db。
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
from streamlit.testing.v1 import AppTest

from scripts.generate_data import generate_data
from src.db import get_connection, table_counts
from src.queries import section_overview
from src.services import update_record

# AppTest 以 bare 模式执行时会打印 ScriptRunContext 警告，这里只保留错误日志。
logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").setLevel(logging.ERROR)

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"
PAGES = ["统计仪表板", "学生管理", "教师管理", "课程管理", "开课班次管理", "选课与退课", "多表查询"]


def run_server_check(log_path: Path) -> None:
    """真实启动 Streamlit 服务器并检查健康接口。"""
    env = os.environ.copy()
    env["UNIVERSITY_DB_PATH"] = str(ROOT / "data" / "university.db")
    env["UNIVERSITY_SKIP_AUTO_SEED"] = "1"
    command = [
        sys.executable, "-m", "streamlit", "run", "app.py",
        "--server.headless=true", "--server.port=8765", "--browser.gatherUsageStats=false",
    ]
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.time() + 40
            while time.time() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Streamlit 提前退出：\n{log_path.read_text(encoding='utf-8', errors='replace')}")
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8765/_stcore/health", timeout=2) as response:
                        if response.status == 200 and response.read().decode().strip() == "ok":
                            return
                except Exception:
                    time.sleep(0.5)
            raise RuntimeError("Streamlit 服务器在 40 秒内未就绪")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


def make_app(db_path: Path) -> AppTest:
    os.environ["UNIVERSITY_DB_PATH"] = str(db_path)
    os.environ["UNIVERSITY_SKIP_AUTO_SEED"] = "1"
    return AppTest.from_file(str(APP_PATH), default_timeout=120)


def button(at: AppTest, label: str):
    for widget in at.button:
        if widget.label == label:
            return widget
    raise AssertionError(f"未找到按钮：{label}")


def guard(at: AppTest, label: str) -> None:
    if at.exception:
        raise AssertionError(f"{label} 抛出异常：{at.exception[0].value}")
    if at.error:
        raise AssertionError(f"{label} 出现错误提示：{[item.value for item in at.error]}")


def section_label(db_path: Path, section_id: int) -> str:
    row = section_overview(db_path).set_index("班次ID").loc[section_id]
    return (
        f"{row['课程代码']} {row['课程名称']} | {row['学期']} "
        f"班号{row['班号']} | 余{int(row['剩余名额'])}"
    )


def run_checks() -> dict:
    checks: list[dict[str, object]] = []

    def record(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    with tempfile.TemporaryDirectory(prefix="university_smoke_") as temp_dir:
        db_path = Path(temp_dir) / "smoke.db"
        generate_data(db_path, students=40, instructors=8, courses=12, sections=20, enrollments=120, reset=True)

        try:
            run_server_check(Path(temp_dir) / "server.log")
            record("Streamlit 服务器启动", True, "健康检查 /_stcore/health 返回 ok")
        except Exception as exc:  # noqa: BLE001
            record("Streamlit 服务器启动", False, str(exc))

        at = make_app(db_path)
        at.run()
        guard(at, "首页")
        title = at.title[0].value if at.title else ""
        record("首页渲染", "大学课程选课与数据库管理系统" in title, f"页面标题：{title}")

        menu = list(at.sidebar.radio[0].options)
        record("侧边栏菜单为简体中文", menu == PAGES, "菜单：" + " / ".join(menu))

        metrics = {item.label: int(item.value) for item in at.metric}
        expected = table_counts(db_path)
        metric_ok = (
            metrics.get("学生") == expected["Students"]
            and metrics.get("教师") == expected["Instructors"]
            and metrics.get("课程") == expected["Courses"]
            and metrics.get("开课班次") == expected["Sections"]
            and metrics.get("选课记录") == expected["Enrollments"]
        )
        record("仪表板指标与数据库一致", metric_ok, f"指标={metrics}，实际={expected}")

        page_errors: list[str] = []
        for page in PAGES:
            at.sidebar.radio[0].set_value(page).run()
            try:
                guard(at, page)
            except AssertionError as exc:
                page_errors.append(str(exc))
        record("七个页面均可打开", not page_errors, "、".join(PAGES) if not page_errors else "；".join(page_errors))

        expected_columns = {
            "学生管理": ["学生ID", "学号", "姓名", "专业", "年级", "邮箱"],
            "教师管理": ["教师ID", "工号", "姓名", "院系", "邮箱"],
            "课程管理": ["课程ID", "课程代码", "课程名称", "学分", "开课院系"],
        }
        observed_columns: dict[str, list[str]] = {}
        for page, expected_labels in expected_columns.items():
            at.sidebar.radio[0].set_value(page).run()
            observed_columns[page] = list(at.dataframe[0].value.columns) if at.dataframe else []
        headers_ok = all(observed_columns[page] == labels for page, labels in expected_columns.items())
        record("基础列表表头为简体中文", headers_ok, f"表头={observed_columns}")

        # 新增学生
        at.sidebar.radio[0].set_value("学生管理").run()
        before = table_counts(db_path)["Students"]
        at.text_input[0].set_value("S9001")
        at.text_input[1].set_value("测试同学")
        at.text_input[2].set_value("软件工程")
        at.number_input[0].set_value(3)
        at.text_input[3].set_value("smoke9001@university.edu.cn")
        button(at, "保存学生").click().run()
        guard(at, "新增学生")
        added = table_counts(db_path)["Students"] == before + 1
        flash_ok = any("操作成功" in item.value for item in at.success)
        record(
            "新增学生并显示成功提示",
            added and flash_ok,
            f"学生数 {before} -> {table_counts(db_path)['Students']}，提示={'操作成功' if flash_ok else '缺失'}",
        )

        # 修改学生
        at.sidebar.radio[0].set_value("学生管理").run()
        at.selectbox[0].set_value("S9001 | 测试同学").run()
        at.text_input[6].set_value("数据科学")
        button(at, "保存修改").click().run()
        guard(at, "修改学生")
        with get_connection(db_path) as connection:
            major = connection.execute("SELECT major FROM Students WHERE student_no = ?", ("S9001",)).fetchone()[0]
        record("修改学生专业", major == "数据科学", f"数据库中的专业：{major}")

        # 删除学生
        at.sidebar.radio[0].set_value("学生管理").run()
        at.selectbox[0].set_value("S9001 | 测试同学").run()
        button(at, "删除学生").click().run()
        guard(at, "删除学生")
        record("删除学生", table_counts(db_path)["Students"] == before, f"学生数恢复为 {before}")

        # 课程增、改、删
        at.sidebar.radio[0].set_value("课程管理").run()
        course_before = table_counts(db_path)["Courses"]
        at.text_input[0].set_value("CS999")
        at.text_input[1].set_value("演示课程")
        at.number_input[0].set_value(3)
        at.text_input[2].set_value("计算机学院")
        button(at, "保存课程").click().run()
        guard(at, "新增课程")
        added_course = table_counts(db_path)["Courses"] == course_before + 1
        at.sidebar.radio[0].set_value("课程管理").run()
        at.selectbox[0].set_value("CS999 | 演示课程").run()
        at.text_input[4].set_value("演示课程（已修改）")
        button(at, "保存修改").click().run()
        guard(at, "修改课程")
        with get_connection(db_path) as connection:
            course_title = connection.execute("SELECT title FROM Courses WHERE course_code = ?", ("CS999",)).fetchone()[0]
        at.sidebar.radio[0].set_value("课程管理").run()
        at.selectbox[0].set_value("CS999 | 演示课程（已修改）").run()
        button(at, "删除课程").click().run()
        guard(at, "删除课程")
        course_ok = added_course and course_title == "演示课程（已修改）" and table_counts(db_path)["Courses"] == course_before
        record("课程新增、修改、删除", course_ok, f"课程数 {course_before} -> {course_before + 1} -> {course_before}，修改后名称：{course_title}")

        # 教师增、改、删
        at.sidebar.radio[0].set_value("教师管理").run()
        instructor_before = table_counts(db_path)["Instructors"]
        at.text_input[0].set_value("T999")
        at.text_input[1].set_value("演示教师")
        at.text_input[2].set_value("计算机学院")
        at.text_input[3].set_value("demo999@university.edu.cn")
        button(at, "保存教师").click().run()
        guard(at, "新增教师")
        added_instructor = table_counts(db_path)["Instructors"] == instructor_before + 1
        at.sidebar.radio[0].set_value("教师管理").run()
        at.selectbox[0].set_value("T999 | 演示教师").run()
        at.text_input[6].set_value("数学学院")
        button(at, "保存修改").click().run()
        guard(at, "修改教师")
        with get_connection(db_path) as connection:
            instructor_dept = connection.execute(
                "SELECT department FROM Instructors WHERE employee_no = ?", ("T999",)
            ).fetchone()[0]
        at.sidebar.radio[0].set_value("教师管理").run()
        at.selectbox[0].set_value("T999 | 演示教师").run()
        button(at, "删除教师").click().run()
        guard(at, "删除教师")
        instructor_ok = (
            added_instructor
            and instructor_dept == "数学学院"
            and table_counts(db_path)["Instructors"] == instructor_before
        )
        record(
            "教师新增、修改、删除",
            instructor_ok,
            f"教师数 {instructor_before} -> {instructor_before + 1} -> {instructor_before}，修改后院系：{instructor_dept}",
        )

        # 班次增、改、删
        at.sidebar.radio[0].set_value("开课班次管理").run()
        section_before = table_counts(db_path)["Sections"]
        at.text_input[0].set_value("2099-2100-1")
        at.text_input[1].set_value("99")
        at.number_input[0].set_value(5)
        at.text_input[2].set_value("周五 16:00-17:40")
        at.text_input[3].set_value("教学楼Z901")
        button(at, "保存班次").click().run()
        guard(at, "新增班次")
        added_section = table_counts(db_path)["Sections"] == section_before + 1
        with get_connection(db_path) as connection:
            new_section_id = connection.execute(
                "SELECT section_id FROM Sections WHERE term = ? AND section_no = ?", ("2099-2100-1", "99")
            ).fetchone()[0]
        new_section_label = f"班次 {new_section_id} | 2099-2100-1 | 99"
        at.sidebar.radio[0].set_value("开课班次管理").run()
        at.selectbox[2].set_value(new_section_label).run()
        at.number_input[1].set_value(8)
        button(at, "保存修改").click().run()
        guard(at, "修改班次容量")
        with get_connection(db_path) as connection:
            new_capacity = connection.execute(
                "SELECT capacity FROM Sections WHERE section_id = ?", (new_section_id,)
            ).fetchone()[0]
        at.sidebar.radio[0].set_value("开课班次管理").run()
        at.selectbox[2].set_value(new_section_label).run()
        button(at, "删除班次").click().run()
        guard(at, "删除班次")
        section_ok = added_section and new_capacity == 8 and table_counts(db_path)["Sections"] == section_before
        record(
            "班次新增、修改容量、删除",
            section_ok,
            f"班次数 {section_before} -> {section_before + 1} -> {section_before}，修改后容量：{new_capacity}",
        )

        # 容量不得低于已选人数（界面拦截）
        with get_connection(db_path) as connection:
            busy = connection.execute(
                """SELECT s.section_id, s.capacity, COUNT(e.enrollment_id) AS enrolled
                   FROM Sections s JOIN Enrollments e ON e.section_id = s.section_id
                   GROUP BY s.section_id HAVING enrolled >= 2 ORDER BY enrolled DESC LIMIT 1"""
            ).fetchone()
        if busy is None:
            record("容量低于已选人数被拒绝", False, "没有可用于测试的班次")
        else:
            busy_id, busy_capacity, busy_enrolled = busy[0], busy[1], busy[2]
            with get_connection(db_path) as connection:
                busy_term, busy_no = connection.execute(
                    "SELECT term, section_no FROM Sections WHERE section_id = ?", (busy_id,)
                ).fetchone()
            at.sidebar.radio[0].set_value("开课班次管理").run()
            at.selectbox[2].set_value(f"班次 {busy_id} | {busy_term} | {busy_no}").run()
            at.number_input[1].set_value(1)
            button(at, "保存修改").click().run()
            shrink_ok = any("容量不能小于当前已选人数" in item.value for item in at.error)
            with get_connection(db_path) as connection:
                unchanged = connection.execute(
                    "SELECT capacity FROM Sections WHERE section_id = ?", (busy_id,)
                ).fetchone()[0]
            record(
                "容量低于已选人数被拒绝",
                shrink_ok and unchanged == busy_capacity,
                f"班次 {busy_id} 已选 {busy_enrolled} 人，容量 {busy_capacity} 未被改小；界面提示："
                + (at.error[0].value if at.error else "无"),
            )

        # 选课
        overview = section_overview(db_path)
        target = overview[overview["剩余名额"] > 2].iloc[0]
        section_id = int(target["班次ID"])
        with get_connection(db_path) as connection:
            students = connection.execute("SELECT student_id, student_no, name FROM Students ORDER BY student_id").fetchall()
            enrolled_ids = {
                row[0]
                for row in connection.execute("SELECT student_id FROM Enrollments WHERE section_id = ?", (section_id,))
            }
        student = next(row for row in students if row[0] not in enrolled_ids)
        student_label = f"{student[1]} | {student[2]}"

        at.sidebar.radio[0].set_value("选课与退课").run()
        at.selectbox[0].set_value(student_label)
        at.selectbox[1].set_value(section_label(db_path, section_id)).run()
        enroll_before = table_counts(db_path)["Enrollments"]
        button(at, "确认选课").click().run()
        guard(at, "选课")
        record(
            "正常选课",
            table_counts(db_path)["Enrollments"] == enroll_before + 1,
            f"选课记录 {enroll_before} -> {table_counts(db_path)['Enrollments']}",
        )

        # 重复选课
        at.selectbox[0].set_value(student_label).run()
        at.selectbox[1].set_value(section_label(db_path, section_id)).run()
        button(at, "确认选课").click().run()
        duplicate_ok = any("不能重复选择同一班次" in item.value for item in at.error)
        record("重复选课提示", duplicate_ok, "界面提示：" + (at.error[0].value if at.error else "无"))

        # 满班
        current = int(section_overview(db_path).set_index("班次ID").loc[section_id, "已选人数"])
        update_record(db_path, "Sections", section_id, {"capacity": current})
        other = next(row for row in students if row[0] not in enrolled_ids and row[0] != student[0])
        at.sidebar.radio[0].set_value("选课与退课").run()
        at.selectbox[0].set_value(f"{other[1]} | {other[2]}").run()
        at.selectbox[1].set_value(section_label(db_path, section_id)).run()
        button(at, "确认选课").click().run()
        full_ok = any("人数已满" in item.value for item in at.error)
        record("满班拦截提示", full_ok, "界面提示：" + (at.error[0].value if at.error else "无"))

        # 退课
        at.sidebar.radio[0].set_value("选课与退课").run()
        at.selectbox[0].set_value(student_label).run()
        if len(at.selectbox) < 3:
            record("退课", False, "未渲染退课下拉框")
        else:
            at.selectbox[2].set_value(at.selectbox[2].options[0]).run()
            before_drop = table_counts(db_path)["Enrollments"]
            button(at, "确认退课").click().run()
            guard(at, "退课")
            record(
                "退课",
                table_counts(db_path)["Enrollments"] == before_drop - 1,
                f"选课记录 {before_drop} -> {table_counts(db_path)['Enrollments']}",
            )

        # 多表查询三种模式
        at.sidebar.radio[0].set_value("多表查询").run()
        query_failures: list[str] = []
        for mode in ["班次容量与教师", "学生课表", "院系选课统计"]:
            at.radio[0].set_value(mode).run()
            try:
                guard(at, f"多表查询-{mode}")
                if not at.dataframe:
                    query_failures.append(f"{mode}：未显示表格")
            except AssertionError as exc:
                query_failures.append(str(exc))
        record(
            "多表查询三种模式",
            not query_failures,
            "、".join(["班次容量与教师", "学生课表", "院系选课统计"]) if not query_failures else "；".join(query_failures),
        )

        # 仪表板图表：AppTest 不解析 st.pyplot 的图形内容，改为统计 Matplotlib 实际创建的图表
        created_figures: list[object] = []
        real_subplots = plt.subplots

        def counting_subplots(*args, **kwargs):
            figure, axis = real_subplots(*args, **kwargs)
            created_figures.append(figure)
            return figure, axis

        plt.subplots = counting_subplots
        try:
            at.sidebar.radio[0].set_value("统计仪表板").run()
        finally:
            plt.subplots = real_subplots
        leaked = plt.get_fignums()
        record(
            "仪表板图表渲染",
            len(created_figures) >= 2 and not leaked,
            f"Matplotlib 实际生成图表 {len(created_figures)} 张，未关闭图表 {len(leaked)} 张",
        )

        # 空数据库
        empty_at = make_app(Path(temp_dir) / "empty.db")
        empty_at.run()
        empty_failures: list[str] = []
        try:
            guard(empty_at, "空数据库首页")
            empty_metrics = {item.label: item.value for item in empty_at.metric}
            if set(empty_metrics.values()) != {"0"}:
                empty_failures.append(f"指标未归零：{empty_metrics}")
        except AssertionError as exc:
            empty_failures.append(str(exc))
        for page in PAGES:
            empty_at.sidebar.radio[0].set_value(page).run()
            try:
                guard(empty_at, f"空数据库-{page}")
            except AssertionError as exc:
                empty_failures.append(str(exc))
        record("空数据状态不崩溃", not empty_failures, "七页均正常显示空状态" if not empty_failures else "；".join(empty_failures))

        # 空白必填项必须被服务层拒绝，且不能写入空字符串记录。
        validation_db = Path(temp_dir) / "validation.db"
        validation_at = make_app(validation_db)
        validation_at.run()
        validation_at.sidebar.radio[0].set_value("学生管理").run()
        button(validation_at, "保存学生").click().run()
        student_errors = [item.value for item in validation_at.error]
        with get_connection(validation_db) as connection:
            student_count = connection.execute("SELECT COUNT(*) FROM Students").fetchone()[0]
        record(
            "空白学生表单被拒绝",
            not validation_at.exception and student_count == 0 and "学号不能为空" in student_errors,
            f"提示={student_errors}，学生记录数={student_count}",
        )

        validation_at.sidebar.radio[0].set_value("课程管理").run()
        button(validation_at, "保存课程").click().run()
        course_errors = [item.value for item in validation_at.error]
        with get_connection(validation_db) as connection:
            course_count = connection.execute("SELECT COUNT(*) FROM Courses").fetchone()[0]
        record(
            "空白课程表单被拒绝",
            not validation_at.exception and course_count == 0 and "课程代码不能为空" in course_errors,
            f"提示={course_errors}，课程记录数={course_count}",
        )

    return {
        "status": "actual",
        "executed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "passed": sum(1 for check in checks if check["passed"]),
        "total": len(checks),
        "checks": checks,
    }


def main() -> None:
    # Windows 的传统 GBK 控制台不能编码页面标题中的 Emoji；日志允许安全替换，
    # JSON 结果仍以 UTF-8 完整保存。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="运行 Streamlit 中文界面冒烟测试")
    parser.add_argument("--output", default="outputs/smoke_results.json")
    args = parser.parse_args()
    result = run_checks()
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for check in result["checks"]:
        print(f"[{'通过' if check['passed'] else '失败'}] {check['name']}：{check['detail']}")
    print(f"冒烟测试结果：{result['passed']}/{result['total']} 通过，已保存 {output}")
    if result["passed"] != result["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

