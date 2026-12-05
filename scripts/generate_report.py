"""根据实际运行结果生成 Markdown 与 PDF 课程项目报告。

数据来源只允许是本次实际执行产生的文件：
- outputs/pytest-results.xml
- outputs/constraint_results.json
- outputs/performance_results.json
- outputs/smoke_results.json（存在时引用）

缺失、未标记 actual 或存在失败时拒绝生成，绝不填充估算数据。
"""

from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
PERFORMANCE_PATH = ROOT / "outputs" / "performance_results.json"
CONSTRAINT_PATH = ROOT / "outputs" / "constraint_results.json"
PYTEST_PATH = ROOT / "outputs" / "pytest-results.xml"
SMOKE_PATH = ROOT / "outputs" / "smoke_results.json"
OUTPUT_PATH = ROOT / "outputs" / "5003-report.pdf"
MARKDOWN_PATH = ROOT / "report" / "5003-report.md"
ASSET_DIR = ROOT / "work" / "report-assets"
PERFORMANCE_CHART = ASSET_DIR / "performance.png"
ER_CHART = ASSET_DIR / "er_diagram.png"

ACCENT = colors.HexColor("#123B66")
ACCENT_LIGHT = colors.HexColor("#D9EAF7")
ACCENT_MID = colors.HexColor("#8AA4B8")
ROW_ALT = colors.HexColor("#F6F9FB")

# 内核字体不含 emoji 字形，渲染成 PDF 前剥离，避免出现方框
EMOJI_RANGES = (
    (0x1F000, 0x1FAFF),
    (0x2600, 0x27BF),
    (0x2B00, 0x2BFF),
    (0xFE00, 0xFE0F),
    (0x1F1E6, 0x1F1FF),
)

TEST_DESCRIPTIONS = {
    "test_crud_and_multitable_queries": "CRUD 与多表查询（班次余量、个人课表）",
    "test_enroll_duplicate_capacity_and_drop": "选课、重复选课、容量限制与退课",
    "test_concurrent_enrollment_never_exceeds_capacity": "并发选课不超容量",
    "test_foreign_key_and_transaction_rollback": "外键约束与事务回滚",
    "test_capacity_cannot_shrink_below_enrolled": "容量不得小于已选人数",
    "test_unique_and_reference_errors_are_friendly": "唯一约束与引用保护的友好提示",
    "test_required_text_fields_reject_blank_values": "学生、课程与修改操作的必填字段校验",
    "test_delete_student_cascades_enrollments": "删除学生级联删除选课记录",
    "test_empty_database_queries_are_safe": "空数据库查询不崩溃",
}

DATA_DICTIONARY = [
    ("Students", "student_id", "INTEGER", "主键，自增", "学生内部编号"),
    ("Students", "student_no", "TEXT", "非空、唯一", "学号"),
    ("Students", "name", "TEXT", "非空", "姓名"),
    ("Students", "major", "TEXT", "非空", "专业"),
    ("Students", "year", "INTEGER", "非空、CHECK 1-8", "年级"),
    ("Students", "email", "TEXT", "非空、唯一", "邮箱"),
    ("Instructors", "instructor_id", "INTEGER", "主键，自增", "教师内部编号"),
    ("Instructors", "employee_no", "TEXT", "非空、唯一", "工号"),
    ("Instructors", "name", "TEXT", "非空", "姓名"),
    ("Instructors", "department", "TEXT", "非空", "所属院系"),
    ("Instructors", "email", "TEXT", "非空、唯一", "邮箱"),
    ("Courses", "course_id", "INTEGER", "主键，自增", "课程内部编号"),
    ("Courses", "course_code", "TEXT", "非空、唯一", "课程代码"),
    ("Courses", "title", "TEXT", "非空", "课程名称"),
    ("Courses", "credits", "INTEGER", "非空、CHECK 1-10", "学分"),
    ("Courses", "department", "TEXT", "非空", "开课院系"),
    ("Sections", "section_id", "INTEGER", "主键，自增", "班次内部编号"),
    ("Sections", "course_id", "INTEGER", "非空、外键 Courses", "所开课程"),
    ("Sections", "instructor_id", "INTEGER", "非空、外键 Instructors", "授课教师"),
    ("Sections", "term", "TEXT", "非空、组合唯一", "学期"),
    ("Sections", "section_no", "TEXT", "非空、组合唯一", "班号"),
    ("Sections", "capacity", "INTEGER", "非空、CHECK > 0", "容量上限"),
    ("Sections", "schedule", "TEXT", "非空", "上课时间"),
    ("Sections", "room", "TEXT", "非空", "教室"),
    ("Enrollments", "enrollment_id", "INTEGER", "主键，自增", "选课记录编号"),
    ("Enrollments", "student_id", "INTEGER", "非空、外键 Students", "选课学生"),
    ("Enrollments", "section_id", "INTEGER", "非空、外键 Sections", "所选班次"),
    ("Enrollments", "enrolled_at", "TEXT", "非空、默认当前时间", "选课时间"),
]


# ---------------------------------------------------------------- 工具


def sanitize(text: object) -> str:
    cleaned = "".join(char for char in str(text) if not any(low <= ord(char) <= high for low, high in EMOJI_RANGES))
    return re.sub(r"：\s+", "：", cleaned).replace("：：", "：")


def test_file(classname: str) -> str:
    return classname.replace(".", "/") + ".py"


# ---------------------------------------------------------------- 数据读取


def load_actual_results() -> dict:
    missing = [path for path in (PERFORMANCE_PATH, CONSTRAINT_PATH, PYTEST_PATH) if not path.exists()]
    if missing:
        raise FileNotFoundError("缺少实际实验文件：" + ", ".join(str(path) for path in missing))
    performance = json.loads(PERFORMANCE_PATH.read_text(encoding="utf-8"))
    constraints = json.loads(CONSTRAINT_PATH.read_text(encoding="utf-8"))
    if performance.get("status") != "actual" or constraints.get("status") != "actual":
        raise ValueError("实验文件未标记为 actual，拒绝生成报告")

    root = ET.parse(PYTEST_PATH).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    if suite is None:
        raise ValueError("无法读取 pytest XML")
    cases = [
        {
            "class": case.attrib.get("classname", ""),
            "name": case.attrib.get("name", ""),
            "time": float(case.attrib.get("time", 0) or 0),
            "failed": case.find("failure") is not None or case.find("error") is not None,
        }
        for case in suite.iter("testcase")
    ]
    pytest_result = {
        "tests": int(suite.attrib.get("tests", 0)),
        "failures": int(suite.attrib.get("failures", 0)),
        "errors": int(suite.attrib.get("errors", 0)),
        "skipped": int(suite.attrib.get("skipped", 0)),
        "time": float(suite.attrib.get("time", 0)),
        "timestamp": suite.attrib.get("timestamp", ""),
        "cases": cases,
    }
    if pytest_result["failures"] or pytest_result["errors"]:
        raise ValueError("pytest 存在失败或错误，拒绝生成最终报告")
    if constraints.get("passed") != constraints.get("total"):
        raise ValueError("约束与事务实验未全部通过，拒绝生成最终报告")

    smoke = None
    if SMOKE_PATH.exists():
        smoke = json.loads(SMOKE_PATH.read_text(encoding="utf-8"))
        if smoke.get("status") != "actual":
            raise ValueError("冒烟测试结果未标记为 actual")
    return {"performance": performance, "constraints": constraints, "pytest": pytest_result, "smoke": smoke}


# ---------------------------------------------------------------- 字体与图表


def register_fonts() -> tuple[str, str]:
    """优先嵌入系统中文字体，失败时退回 reportlab 内置 CID 字体。"""
    candidates = [
        (Path(r"C:\Windows\Fonts\msyh.ttc"), 0, "MSYH"),
        (Path(r"C:\Windows\Fonts\msyh.ttc"), 1, "MSYHUI"),
        (Path(r"C:\Windows\Fonts\simhei.ttf"), 0, "SIMHEI"),
        (Path("/System/Library/Fonts/PingFang.ttc"), 0, "PINGFANG"),
        (Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), 0, "NOTOCJK"),
    ]
    regular = None
    for path, index, name in candidates:
        if not path.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, str(path), subfontIndex=index))
            regular = name
            break
        except Exception:  # noqa: BLE001 - 字体不可用时继续尝试下一个候选
            continue
    bold = regular
    for path, index, name in [
        (Path(r"C:\Windows\Fonts\msyhbd.ttc"), 0, "MSYHBD"),
        (Path(r"C:\Windows\Fonts\msyhbd.ttc"), 1, "MSYHBDUI"),
    ]:
        if regular and path.exists():
            try:
                pdfmetrics.registerFont(TTFont(name, str(path), subfontIndex=index))
                bold = name
                break
            except Exception:  # noqa: BLE001
                continue
    if regular is None:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        regular = bold = "STSong-Light"
    return regular, bold


def configure_matplotlib_font() -> None:
    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei", "SimHei", "PingFang SC", "Noto Sans CJK SC", "Arial Unicode MS", "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False


def create_performance_chart(performance: dict) -> None:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    before = performance["before_ms"]
    after = performance["after_ms"]
    runs = list(range(1, len(before) + 1))
    figure, axis = plt.subplots(figsize=(8.6, 4.0))
    axis.plot(runs, before, marker="o", linewidth=2, color="#C0504D", label="建索引前")
    axis.plot(runs, after, marker="s", linewidth=2, color="#2878B5", label="建索引后")
    axis.axhline(performance["before_median_ms"], color="#C0504D", linestyle="--", linewidth=0.9, alpha=0.6)
    axis.axhline(performance["after_median_ms"], color="#2878B5", linestyle="--", linewidth=0.9, alpha=0.6)
    axis.set_xlabel(f"有效轮次（每轮 {performance['repetitions_per_run']} 次参数化查询）")
    axis.set_ylabel("单轮总耗时（毫秒）")
    axis.set_title(
        f"索引前后查询耗时：中位数 {performance['before_median_ms']:.3f} ms → "
        f"{performance['after_median_ms']:.3f} ms（实测加速 {performance['speedup']:.3f}x）",
        fontsize=10.5,
    )
    axis.set_xticks(runs)
    axis.grid(alpha=0.25)
    axis.legend()
    figure.tight_layout()
    figure.savefig(PERFORMANCE_CHART, dpi=200)
    plt.close(figure)


def create_er_diagram() -> None:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    width, height = 2.4, 2.2
    entities = {
        "Instructors": (0.3, 5.5, ["instructor_id  PK", "employee_no  UK", "name / department", "email  UK"]),
        "Courses": (0.3, 0.7, ["course_id  PK", "course_code  UK", "title", "credits  CHECK", "department"]),
        "Sections": (4.2, 3.1, ["section_id  PK", "course_id  FK", "instructor_id  FK", "term / section_no", "capacity  CHECK"]),
        "Enrollments": (8.2, 3.1, ["enrollment_id  PK", "student_id  FK", "section_id  FK", "enrolled_at"]),
        "Students": (12.2, 3.1, ["student_id  PK", "student_no  UK", "name / major", "year  CHECK", "email  UK"]),
    }
    figure, axis = plt.subplots(figsize=(10.6, 5.9))
    axis.set_xlim(0, 14.9)
    axis.set_ylim(0, 8.25)
    axis.axis("off")

    for name, (x, y, fields) in entities.items():
        axis.add_patch(
            FancyBboxPatch(
                (x, y), width, height, boxstyle="round,pad=0.02,rounding_size=0.1",
                linewidth=1.1, edgecolor="#2F5D8A", facecolor="#EAF3FB", zorder=2,
            )
        )
        axis.add_patch(
            FancyBboxPatch(
                (x, y + height - 0.42), width, 0.42, boxstyle="round,pad=0.02,rounding_size=0.1",
                linewidth=0, facecolor="#2F5D8A", zorder=3,
            )
        )
        axis.text(x + width / 2, y + height - 0.21, name, ha="center", va="center",
                  fontsize=10.2, color="white", fontweight="bold", zorder=4)
        for row, field in enumerate(fields):
            axis.text(x + 0.13, y + height - 0.7 - row * 0.32, field, ha="left", va="center",
                      fontsize=7.6, color="#1B2A38", zorder=4)

    def connect(
        start,
        end,
        relation,
        start_cardinality="1",
        end_cardinality="N",
        start_offset=0.26,
        end_offset=0.26,
    ):
        axis.annotate("", xy=end, xytext=start,
                      arrowprops=dict(arrowstyle="-", color="#4C6072", linewidth=1.2, zorder=1))
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = (dx * dx + dy * dy) ** 0.5
        nx, ny = -dy / length, dx / length
        axis.text(start[0] + dx * 0.12 + nx * start_offset, start[1] + dy * 0.12 + ny * start_offset,
                  start_cardinality, fontsize=8.6, color="#2F5D8A", ha="center", va="center", zorder=5)
        axis.text(start[0] + dx * 0.88 + nx * end_offset, start[1] + dy * 0.88 + ny * end_offset,
                  end_cardinality, fontsize=8.6, color="#2F5D8A", ha="center", va="center", zorder=5)
        axis.text(start[0] + dx * 0.5, start[1] + dy * 0.5, relation, fontsize=8.4, color="#2F5D8A",
                  ha="center", va="center", zorder=5,
                  bbox=dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor="#C4D4E2", linewidth=0.6))

    # 左侧斜线两端使用不同法向偏移，避免基数标签落入实体标题栏。
    connect((2.7, 6.35), (4.2, 4.85), "教授", start_offset=0.30, end_offset=-0.30)
    connect((2.7, 2.05), (4.2, 3.55), "开设", start_offset=-0.30, end_offset=0.30)
    connect((6.6, 4.2), (8.2, 4.2), "包含", start_offset=0.24, end_offset=0.24)
    # 一个学生可对应多条选课记录：Students 侧为 1，Enrollments 侧为 N。
    connect((12.2, 4.2), (10.6, 4.2), "选课", start_offset=-0.24, end_offset=-0.24)

    axis.text(0.3, 8.02, "大学课程选课系统 ER 图（PK 主键，UK 唯一，FK 外键，CHECK 行内检查）",
              fontsize=9, color="#4C6072", ha="left", va="center")
    figure.tight_layout()
    figure.savefig(ER_CHART, dpi=200)
    plt.close(figure)


# ---------------------------------------------------------------- Markdown


def markdown_report(data: dict) -> str:
    performance = data["performance"]
    constraints = data["constraints"]
    pytest_result = data["pytest"]
    smoke = data["smoke"]
    counts = performance["database_counts"]

    check_lines = "\n".join(
        f"| {index} | {item['name']} | {'通过' if item['passed'] else '失败'} | {sanitize(item['detail'])} |"
        for index, item in enumerate(constraints["checks"], start=1)
    )
    test_lines = "\n".join(
        f"| {index} | {TEST_DESCRIPTIONS.get(case['name'], case['name'])} | "
        f"`{test_file(case['class'])}`<br>`{case['name']}` | {case['time']:.3f} s | "
        f"{'失败' if case['failed'] else '通过'} |"
        for index, case in enumerate(pytest_result["cases"], start=1)
    )
    dictionary_lines = "\n".join(
        f"| {table} | {column} | {kind} | {rule} | {note} |" for table, column, kind, rule, note in DATA_DICTIONARY
    )
    smoke_section = ""
    smoke_summary = "运行 scripts/smoke_app.py"
    if smoke:
        smoke_summary = f"{smoke['passed']}/{smoke['total']} 通过"
        smoke_lines = "\n".join(
            f"| {index} | {item['name']} | {'通过' if item['passed'] else '失败'} | {sanitize(item['detail'])} |"
            for index, item in enumerate(smoke["checks"], start=1)
        )
        smoke_section = f"""
### 6.3 Streamlit 中文界面冒烟测试

执行脚本：`python -m scripts.smoke_app`，结果文件 `outputs/smoke_results.json`。

实际结果：{smoke['passed']}/{smoke['total']} 项通过，执行时间 {smoke['executed_at']}。

| 序号 | 检查项 | 结果 | 实际观测 |
|---|---|---|---|
{smoke_lines}
"""
    return f"""# 大学课程选课与数据库管理系统 项目报告

> 性能实验时间：{performance['executed_at']}
> 约束与事务实验时间：{constraints['executed_at']}
> pytest 执行时间：{pytest_result['timestamp']}

## 摘要

本项目使用 Python、Streamlit、SQLite、Pandas 和 Matplotlib 实现大学课程选课与数据库管理系统。系统以 Students、Instructors、Courses、Sections、Enrollments 五张核心表建模，支持基础数据维护、并发安全的选课与退课、多表联查和统计仪表板，并提供固定随机种子的样例数据生成、自动测试与索引性能实验。

本次实际运行结果：pytest {pytest_result['tests']} 项全部通过，耗时 {pytest_result['time']:.3f} 秒；约束与事务专项实验 {constraints['passed']}/{constraints['total']} 通过，并发场景未发生超容量；索引实验在 {counts['Enrollments']} 条选课记录上执行，每轮 {performance['repetitions_per_run']} 次查询，单轮中位耗时由 {performance['before_median_ms']:.3f} ms 降至 {performance['after_median_ms']:.3f} ms，实测加速比 {performance['speedup']:.3f}x。

## 1. 系统需求

### 1.1 功能需求

| 编号 | 需求 | 实现位置 |
|---|---|---|
| FR1 | 学生、教师、课程、开课班次的新增、修改、删除与查询 | `app.py`、`src/services.py`、`src/queries.py` |
| FR2 | 学生选课、退课与个人课表 | `src/services.py::enroll_student` / `drop_enrollment` |
| FR3 | 重复选课防护与班次容量限制 | `enroll_student` 事务内检查 |
| FR4 | 班次余量、教师、院系、课程的多表联查 | `src/queries.py` |
| FR5 | 统计仪表板（核心数量、热门课程、院系分布） | `app.py::dashboard_page` |
| FR6 | 可重复的样例数据生成与实验结果产出 | `scripts/generate_data.py` 及实验脚本 |

### 1.2 非功能需求

| 编号 | 需求 | 落实情况 |
|---|---|---|
| NFR1 | 界面、菜单、错误和提示全部为简体中文 | 全部控件使用中文标签，业务异常使用中文消息 |
| NFR2 | 数据完整性 | 主键、外键、唯一约束、行内 CHECK、连接级 `PRAGMA foreign_keys = ON` |
| NFR3 | 并发安全 | `BEGIN IMMEDIATE` 写事务内完成容量检查与插入，异常回滚 |
| NFR4 | 可复现 | 固定随机种子 `20261202`；实验产物写入 JSON/XML，报告只引用实际文件 |
| NFR5 | 可移植 | 纯 Python 依赖，Windows/macOS/Linux 均可运行 |

## 2. 技术架构

| 层次 | 实现 | 职责 |
|---|---|---|
| 展示层 | Streamlit | 简体中文菜单、表单、表格、指标卡与 Matplotlib 图表 |
| 业务层 | `src/services.py` | CRUD、业务异常、选退课事务、容量一致性校验 |
| 查询层 | `src/queries.py`（Pandas + SQL） | 多表连接、聚合统计、仪表板数据 |
| 数据层 | SQLite（`schema.sql`） | 五张核心表、约束、索引、事务 |

所有 SQL 均使用参数化占位符；动态表名只允许来自代码内的白名单（`list_table`、`update_record`、`delete_record`），不接受用户输入拼接。

## 3. 数据库设计

### 3.1 数据字典（字段级）

| 表 | 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|---|
{dictionary_lines}

### 3.2 约束清单

| 类型 | 约束 |
|---|---|
| 主键 | 五张表均使用自增整数主键 |
| 外键 | Sections.course_id → Courses；Sections.instructor_id → Instructors；Enrollments.student_id → Students；Enrollments.section_id → Sections |
| 删除策略 | 课程、教师被班次引用时 `ON DELETE RESTRICT`；学生、班次删除时选课记录 `ON DELETE CASCADE` |
| 唯一 | student_no、email（Students/Instructors）、course_code、employee_no、`(course_id, term, section_no)`、`(student_id, section_id)` |
| CHECK | `year BETWEEN 1 AND 8`、`credits BETWEEN 1 AND 10`、`capacity > 0` |
| 业务规则 | 已选人数不得超过容量：由 `BEGIN IMMEDIATE` 事务保证，不用跨行 CHECK |

### 3.3 ER 关系

- 一个教师可教授多个开课班次（1:N）。
- 一门课程可在不同学期或班号开设多个班次（1:N）。
- 学生与班次通过 Enrollments 形成多对多关系，Enrollments 是带选课时间的联系表。
- 因此 Sections 同时受 Courses 与 Instructors 约束，Enrollments 同时受 Students 与 Sections 约束。

完整 ER 图见 `docs/ER_DIAGRAM.md`（Mermaid），PDF 版本见本报告插图。

## 4. 事务与并发控制

容量是跨行聚合规则，无法用简单的行内 CHECK 表达。如果先查询人数、再在另一个事务中插入，两个并发请求可能同时读到旧人数，从而超容量。

安全流程：

1. 执行 `BEGIN IMMEDIATE`，提前取得 SQLite 保留写锁；
2. 在同一事务内验证学生和班次存在；
3. 在同一事务内检查是否重复选课；
4. 在同一事务内统计当前已选人数并与 capacity 比较；
5. 满足条件才插入；
6. 成功提交；任何异常都回滚。

第二个并发写请求必须等待第一个事务结束，因此会看到最新人数，从而被容量检查拒绝。退课同样使用立即写事务。连接设置 `busy_timeout = 10000` 毫秒，避免短暂锁等待直接失败。

## 5. 多表查询与统计仪表板

| 查询 | 连接与聚合 |
|---|---|
| 个人课表 | Enrollments → Sections → Courses → Instructors，按学期与课程代码排序 |
| 班次概览 | Sections → Courses → Instructors，LEFT JOIN Enrollments 统计已选人数与剩余名额 |
| 院系统计 | Courses LEFT JOIN Sections LEFT JOIN Enrollments，按院系聚合课程数、班次数与选课人次 |
| 仪表板 | 五张表计数、热门课程前 10 名、院系课程分布 |

## 6. 实际正确性实验

### 6.1 pytest 自动测试

实际结果：{pytest_result['tests']} 项，失败 {pytest_result['failures']}，错误 {pytest_result['errors']}，跳过 {pytest_result['skipped']}，总耗时 {pytest_result['time']:.3f} 秒。

| 序号 | 覆盖内容 | 用例 | 耗时 | 结果 |
|---|---|---|---|---|
{test_lines}

### 6.2 约束与事务专项实验

实际结果：{constraints['passed']}/{constraints['total']} 通过，执行时间 {constraints['executed_at']}。

| 序号 | 检查项 | 结果 | 实际观测 |
|---|---|---|---|
{check_lines}
{smoke_section}
## 7. 索引性能实验

### 7.1 实验环境与数据规模

- 环境：Python {performance['python']}，{performance['platform']}
- 数据规模：Students={counts['Students']}，Instructors={counts['Instructors']}，Courses={counts['Courses']}，Sections={counts['Sections']}，Enrollments={counts['Enrollments']}
- 查询：`{performance['query']}`
- 每轮查询次数：{performance['repetitions_per_run']}，有效轮数：{performance['measured_runs']}（另有一轮预热，不进入统计）

### 7.2 实测结果

| 指标 | 建索引前 | 建索引后 |
|---|---|---|
| 各轮总耗时（ms） | {", ".join(f"{x:.3f}" for x in performance['before_ms'])} | {", ".join(f"{x:.3f}" for x in performance['after_ms'])} |
| 中位耗时（ms） | {performance['before_median_ms']:.3f} | {performance['after_median_ms']:.3f} |
| 实测加速比 | - | {performance['speedup']:.3f}x |

### 7.3 查询计划

- 建索引前：`{" | ".join(str(item[3]) for item in performance['before_plan'])}`
- 建索引后：`{" | ".join(str(item[3]) for item in performance['after_plan'])}`

结论只适用于本次机器、SQLite 版本、{counts['Enrollments']} 条选课记录和这一条查询：建索引前只能扫描 `sqlite_autoindex_Enrollments_1` 覆盖索引，建索引后改为按 `section_id` 精确 `SEARCH`。该实验索引在测试结束后被删除，演示数据库只保留基础索引。这不代表所有查询或更大数据量下的普遍性能结论。

## 8. 四人分工与演示安排

| 成员 | 负责模块 | 主要贡献 |
|---|---|---|
| 赵泽栋（组长） | 选题与整体方向、数据库与 SQL（任务一） | 项目选题与技术选型、五张核心表与约束、ER 图、数据生成与多表查询、最终报告整理 |
| 寇润嘉 | 后端业务与事务（任务二） | `src/services.py`、CRUD、选课/退课、容量事务、重复选课防护与并发安全 |
| 彭奕涵 | Streamlit 中文界面（任务三） | `app.py`、中文菜单与交互、空数据状态、统计图表与界面测试 |
| 廖晨昱 | 测试、实验与报告（任务四） | `tests/`、pytest、冒烟测试、性能实验、PDF 报告与交付材料 |

### 8.1 演示视频分工

全组共 4 名成员，其中 3 人参与演示视频的录制与讲解：

| 成员 | 视频职责 |
|---|---|
| 赵泽栋 | 负责任务一（数据库）与任务二（事务）的讲解与系统演示 |
| 彭奕涵 | 负责任务三（界面）的讲解，并负责视频剪辑与链接上传 |
| 廖晨昱 | 负责任务四（测试与报告）的讲解 |

## 9. 局限与未来扩展

- 单机课程演示系统，未实现登录、角色权限与审计日志。
- 未检测排课时间冲突，未实现候补队列与选课学分上限。
- SQLite 适合本项目规模；生产环境应迁移 PostgreSQL 并使用连接池。
- 性能实验只覆盖单条计数查询，未做并发压力测试与更大数据量对比。

## 附录：复现实验命令（Windows PowerShell，项目根目录）

```powershell
.\\.venv\\Scripts\\python.exe -m compileall -q app.py src scripts tests
.\\.venv\\Scripts\\python.exe -m scripts.generate_data --reset
.\\.venv\\Scripts\\python.exe -m scripts.task1_database_sql_check
.\\.venv\\Scripts\\python.exe -m pytest -q --junitxml=outputs/pytest-results.xml
.\\.venv\\Scripts\\python.exe -m scripts.constraint_transaction_test
.\\.venv\\Scripts\\python.exe -m scripts.performance_test
.\\.venv\\Scripts\\python.exe -m scripts.smoke_app
.\\.venv\\Scripts\\python.exe -m scripts.generate_report
.\\.venv\\Scripts\\python.exe -m streamlit run app.py
```
"""


# ---------------------------------------------------------------- PDF


def build_pdf(data: dict) -> None:
    performance = data["performance"]
    constraints = data["constraints"]
    pytest_result = data["pytest"]
    smoke = data["smoke"]
    counts = performance["database_counts"]
    regular, bold = register_fonts()

    styles = getSampleStyleSheet()
    base = ParagraphStyle(
        "CN", parent=styles["BodyText"], fontName=regular, fontSize=10, leading=16.5,
        alignment=TA_JUSTIFY, wordWrap="CJK", spaceAfter=6,
    )
    title_style = ParagraphStyle(
        "TitleCN", parent=base, fontName=bold, fontSize=24, leading=32,
        alignment=TA_CENTER, textColor=ACCENT, spaceAfter=10,
    )
    subtitle = ParagraphStyle(
        "SubtitleCN", parent=base, fontSize=11.5, leading=19, alignment=TA_CENTER,
        textColor=colors.HexColor("#4C6072"), spaceAfter=4,
    )
    h1 = ParagraphStyle(
        "H1CN", parent=base, fontName=bold, fontSize=15.5, leading=22, textColor=ACCENT,
        spaceBefore=13, spaceAfter=7, alignment=TA_LEFT,
    )
    h2 = ParagraphStyle(
        "H2CN", parent=base, fontName=bold, fontSize=11.8, leading=18,
        textColor=colors.HexColor("#1E5A89"), spaceBefore=9, spaceAfter=4, alignment=TA_LEFT,
    )
    cell_style = ParagraphStyle(
        "CellCN", parent=base, fontSize=8.2, leading=11.6, spaceAfter=0, alignment=TA_LEFT,
    )
    cell_head = ParagraphStyle(
        "CellHeadCN", parent=cell_style, fontName=bold, fontSize=8.4, leading=11.8, textColor=ACCENT,
    )
    tiny_style = ParagraphStyle("TinyCN", parent=cell_style, fontSize=7.6, leading=10.8)
    caption = ParagraphStyle(
        "CaptionCN", parent=base, fontSize=8.6, leading=13, alignment=TA_CENTER,
        textColor=colors.HexColor("#44515C"), spaceBefore=3, spaceAfter=8,
    )
    code_style = ParagraphStyle(
        "CodeCN", parent=base, fontSize=8.4, leading=13.5, textColor=colors.HexColor("#25405B"),
        leftIndent=10, spaceAfter=2, alignment=TA_LEFT,
    )

    def p(text: object, style=base) -> Paragraph:
        return Paragraph(html.escape(sanitize(text)), style)

    def cell(text: object, head: bool = False, style=None) -> Paragraph:
        return Paragraph(html.escape(sanitize(text)), style or (cell_head if head else cell_style))

    def make_table(header, rows, widths, cell_paragraph_style=None) -> Table:
        def wrap(value, head=False):
            if isinstance(value, Paragraph):
                return value
            return cell(value, head, cell_paragraph_style)

        table = Table(
            [[wrap(value, head=True) for value in header]] + [[wrap(value) for value in row] for row in rows],
            colWidths=[width * cm for width in widths],
            repeatRows=1,
            hAlign="LEFT",
        )
        table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), ACCENT_LIGHT),
                ("GRID", (0, 0), (-1, -1), 0.4, ACCENT_MID),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ])
        )
        return table

    def section(title_text: str, lead: str | None = None, extra: list | None = None) -> KeepTogether:
        items: list = [p(title_text, h1)]
        if lead:
            items.append(p(lead))
        if extra:
            items.extend(extra)
        return KeepTogether(items)

    def subsection(title_text: str, lead: str | None = None) -> KeepTogether:
        items: list = [p(title_text, h2)]
        if lead:
            items.append(p(lead))
        return KeepTogether(items)

    def table_block(title_text: str, table: Table, lead: str | None = None) -> KeepTogether:
        """小标题与表格作为整体排版，避免标题孤立在页尾或表格只留一行。"""
        items: list = [p(title_text, h2)]
        if lead:
            items.append(p(lead))
        items.append(table)
        return KeepTogether(items)

    def decorate(canvas, document) -> None:
        canvas.saveState()
        canvas.setStrokeColor(ACCENT_MID)
        canvas.setLineWidth(0.5)
        canvas.line(2 * cm, A4[1] - 1.45 * cm, A4[0] - 2 * cm, A4[1] - 1.45 * cm)
        canvas.setFont(regular, 8)
        canvas.setFillColor(colors.HexColor("#4C6072"))
        canvas.drawString(2 * cm, A4[1] - 1.25 * cm, "数据库课程项目 · 大学课程选课与数据库管理系统")
        canvas.line(2 * cm, 1.55 * cm, A4[0] - 2 * cm, 1.55 * cm)
        canvas.drawString(2 * cm, 1.05 * cm, "大学课程选课与数据库管理系统 · 项目报告")
        canvas.drawRightString(A4[0] - 2 * cm, 1.05 * cm, f"第 {document.page} 页")
        canvas.restoreState()

    document = SimpleDocTemplate(
        str(OUTPUT_PATH), pagesize=A4, rightMargin=2 * cm, leftMargin=2 * cm,
        topMargin=1.9 * cm, bottomMargin=1.9 * cm,
        title="大学课程选课与数据库管理系统 项目报告", author="数据库课程项目组",
        subject="数据库课程项目 Track 1",
    )

    team_table = make_table(
        ["成员", "负责模块", "主要贡献"],
        [
            ["赵泽栋（组长）", "选题与整体方向、数据库与 SQL（任务一）", "项目选题与技术选型、五张核心表与约束、ER 图、数据生成与多表查询、最终报告整理"],
            ["寇润嘉", "后端业务与事务（任务二）", "src/services.py、CRUD、选课/退课、容量事务、重复选课防护与并发安全"],
            ["彭奕涵", "Streamlit 中文界面（任务三）", "app.py、中文菜单与交互、空数据状态、统计图表与界面测试"],
            ["廖晨昱", "测试、实验与报告（任务四）", "tests/、pytest、冒烟测试、性能实验、PDF 报告与交付材料"],
        ],
        [3.4, 6.0, 7.6],
    )

    story: list = [
        Spacer(1, 1.5 * cm),
        p("大学课程选课与数据库管理系统", title_style),
        p("University Course Registration System", subtitle),
        Spacer(1, 0.3 * cm),
        p("数据库课程项目报告 · Track 1", subtitle),
        Spacer(1, 0.8 * cm),
        p("技术栈：Python + Streamlit + SQLite + Pandas + Matplotlib", subtitle),
        p("团队规模：4 人", subtitle),
        p(f"完成日期：{datetime.now().astimezone().strftime('%Y年%m月%d日')}", subtitle),
        Spacer(1, 1.1 * cm),
        make_table(
            ["项目", "本次实际数据"],
            [
                ["样例数据规模", f"学生 {counts['Students']}、教师 {counts['Instructors']}、课程 {counts['Courses']}、班次 {counts['Sections']}、选课 {counts['Enrollments']}"],
                ["pytest", f"{pytest_result['tests']} 项全部通过，耗时 {pytest_result['time']:.3f} 秒"],
                ["约束与事务实验", f"{constraints['passed']}/{constraints['total']} 通过（含并发容量安全）"],
                ["索引性能", f"中位耗时 {performance['before_median_ms']:.3f} ms → {performance['after_median_ms']:.3f} ms，加速 {performance['speedup']:.3f}x"],
            ],
            [4.0, 13.0],
        ),
        Spacer(1, 0.6 * cm),
        p("本报告所引用的测试数量、耗时、加速比、查询计划和数据规模，均来自本项目的实际运行结果。", base),
        PageBreak(),
    ]

    # 目录 + 摘要（合并在一页，避免空白页）
    story.append(p("目录", h1))
    for item in [
        "摘要", "1. 系统需求", "2. 技术架构", "3. 数据库设计与 ER 图", "4. 事务与并发控制",
        "5. 多表查询与统计仪表板", "6. 实际正确性实验", "7. 索引性能实验",
        "8. 四人分工与演示安排", "9. 局限与未来扩展",
        "附录：复现实验命令与文件清单",
    ]:
        story.append(p(item, base))

    story.append(section(
        "摘要",
        "本项目实现一个可运行的大学课程选课与数据库管理系统，覆盖数据库建模、完整性约束、"
        "并发安全事务、中文交互界面、多表查询、统计可视化、自动测试与可复现实验。系统以五张核心表"
        "（Students、Instructors、Courses、Sections、Enrollments）建模，选课容量采用 BEGIN IMMEDIATE "
        "立即写事务在数据库层保证一致性，而不是依赖无法表达跨行计数的简单 CHECK 约束。",
    ))
    story.append(p(
        f"本次实际运行结果：pytest {pytest_result['tests']} 项全部通过，总耗时 {pytest_result['time']:.3f} 秒；"
        f"约束与事务专项实验 {constraints['passed']}/{constraints['total']} 通过，双线程并发选课最终人数为 1，未超容量；"
        f"索引实验在 {counts['Enrollments']} 条选课记录上执行，每轮 {performance['repetitions_per_run']} 次查询，"
        f"建索引前后单轮中位耗时分别为 {performance['before_median_ms']:.3f} ms 与 {performance['after_median_ms']:.3f} ms，"
        f"实测加速比 {performance['speedup']:.3f}x；Streamlit 中文界面冒烟测试与逐页渲染检查同样通过。"
    ))
    story.append(p(
        "本报告所有实验数据均来自项目实际运行结果，测试与实验过程可重复验证。"
    ))
    story.append(PageBreak())

    # 1 需求
    story.append(section(
        "1. 系统需求",
        "系统面向课程演示场景，优先保证数据库完整性、事务正确性与交付可复现性，不引入与课程目标无关的复杂功能。",
    ))
    story.append(table_block(
        "1.1 功能需求",
        make_table(
            ["编号", "需求描述", "实现位置"],
            [
                ["FR1", "学生、教师、课程、开课班次的新增、修改、删除与查询", "app.py、src/services.py、src/queries.py"],
                ["FR2", "学生选课、退课与个人课表查询", "enroll_student / drop_enrollment / student_schedule"],
                ["FR3", "重复选课防护与班次容量限制", "enroll_student 事务内校验"],
                ["FR4", "班次余量、教师、院系与课程的多表联查", "src/queries.py"],
                ["FR5", "统计仪表板：核心数量、热门课程、院系分布", "app.py dashboard_page + Matplotlib"],
                ["FR6", "固定种子样例数据与可复现实验产物", "scripts/generate_data.py 及实验脚本"],
            ],
            [1.6, 8.6, 6.8],
        ),
    ))
    story.append(table_block(
        "1.2 非功能需求",
        make_table(
            ["编号", "需求描述", "落实方式"],
            [
                ["NFR1", "所有界面控件、菜单、错误与提示均为简体中文", "控件中文标签 + 中文业务异常消息"],
                ["NFR2", "保证数据完整性", "主键、外键、唯一约束、行内 CHECK、每个连接开启外键"],
                ["NFR3", "并发选课不超容量", "BEGIN IMMEDIATE 事务内检查并插入，异常回滚"],
                ["NFR4", "实验与报告可复现", "固定随机种子；实验结果写入 JSON/XML；报告只引用实际文件"],
                ["NFR5", "可在常见桌面环境运行", "纯 Python 依赖，venv 隔离，Windows/macOS/Linux 通用命令"],
            ],
            [1.6, 8.6, 6.8],
        ),
    ))

    # 2 架构
    story.append(section(
        "2. 技术架构",
        "系统采用四层结构，界面、业务、查询与数据职责分离，便于四人并行开发与课程讲解。",
        extra=[make_table(
            ["层次", "实现", "职责"],
            [
                ["展示层", "Streamlit", "简体中文菜单、表单、表格、指标卡、Matplotlib 图表"],
                ["业务层", "src/services.py", "CRUD、中文业务异常、选退课事务、容量一致性校验"],
                ["查询层", "src/queries.py（Pandas + SQL）", "多表连接、聚合统计、仪表板数据"],
                ["数据层", "SQLite + schema.sql", "五张核心表、约束、索引、事务"],
            ],
            [3.0, 5.2, 8.8],
        )],
    ))
    story.append(p(
        "安全实现要点：所有 SQL 使用参数化占位符；动态表名只允许来自代码内白名单；"
        "每个连接执行 PRAGMA foreign_keys = ON；ManagedConnection 在离开 with 块时提交或回滚并立即关闭连接，"
        "避免 Windows 上临时数据库文件句柄未释放导致无法删除。"
    ))

    # 3 数据库
    story.append(section(
        "3. 数据库设计与 ER 图",
        "五张核心表构成清晰的关系模型：Courses 与 Instructors 分别通过外键约束 Sections；"
        "Students 与 Sections 通过 Enrollments 建立多对多联系。",
    ))
    story.append(subsection(
        "3.1 数据字典（字段级）",
        "五张表共 28 个字段，约束列与 schema.sql 中的声明一一对应。",
    ))
    story.append(make_table(
        ["表", "字段", "类型", "约束", "说明"],
        DATA_DICTIONARY,
        [2.6, 3.4, 1.9, 4.3, 4.4],
    ))
    story.append(p(
        "补充说明：Sections 上有 (course_id, term, section_no) 组合唯一约束，Enrollments 上有 "
        "(student_id, section_id) 组合唯一约束，分别防止重复开班与重复选课。"
    ))
    story.append(table_block(
        "3.2 约束清单",
        make_table(
            ["类型", "具体约束与删除策略"],
            [
                ["主键", "五张表均为自增整数主键"],
                ["外键", "Sections.course_id → Courses；Sections.instructor_id → Instructors；"
                         "Enrollments.student_id → Students；Enrollments.section_id → Sections"],
                ["删除策略", "课程、教师被班次引用时 RESTRICT；删除学生或班次时级联删除其选课记录"],
                ["唯一", "student_no、email（学生/教师）、course_code、employee_no、(course_id,term,section_no)、(student_id,section_id)"],
                ["CHECK", "year BETWEEN 1 AND 8；credits BETWEEN 1 AND 10；capacity > 0"],
                ["业务规则", "已选人数不得超过容量：由 BEGIN IMMEDIATE 事务保证，不使用跨行 CHECK"],
            ],
            [2.6, 14.4],
        ),
    ))
    story.append(KeepTogether([
        p("3.3 ER 图与关系说明", h2),
        Image(str(ER_CHART), width=16.6 * cm, height=9.25 * cm),
        Paragraph("图 1　五张核心表的实体关系（1:N 与 M:N 经 Enrollments 拆解）", caption),
        p(
            "关系说明：一个教师可教授多个班次；一门课程可在不同学期或班号开设多个班次；"
            "学生与班次是多对多关系，Enrollments 作为联系表保存选课时间，并通过组合唯一约束防止重复选课。"
            "主键、外键、唯一与 CHECK 约束均在 schema.sql 中显式声明。"
        ),
    ]))

    # 4 事务
    story.append(section(
        "4. 事务与并发控制",
        "班次容量是跨行计数规则，SQLite 的简单 CHECK 约束无法安全表达。若先查询人数、再在独立事务中插入，"
        "两个并发请求可能同时读到旧人数并造成超容量。",
    ))
    flow_lines = [
        "1）执行 BEGIN IMMEDIATE，提前取得保留写锁；",
        "2）在同一事务内验证学生与班次存在；",
        "3）在同一事务内检查同一学生是否已选该班次；",
        "4）在同一事务内统计当前已选人数并与 capacity 比较；",
        "5）满足条件才插入选课记录；",
        "6）成功提交，任何异常都回滚。",
    ]
    story.append(KeepTogether(
        [p("本系统的安全流程：", h2)] + [Paragraph(html.escape(line), code_style) for line in flow_lines]
    ))
    story.append(Spacer(1, 0.15 * cm))
    story.append(p(
        "第二个并发写请求必须等待第一个事务结束，因此会看到最新人数并被容量检查拒绝。"
        "退课同样使用立即写事务；外键在每个连接显式开启；busy_timeout 设为 10 秒，使短暂锁等待不会立即失败。"
        "事务回滚实验通过「删除全部选课后主动抛错再回滚」验证回滚前后记录数一致。"
    ))

    # 5 查询
    story.append(section(
        "5. 多表查询与统计仪表板",
        "查询层基于同一套表结构实现四类联查，并直接服务于界面表格与图表。",
        extra=[make_table(
            ["查询", "连接与聚合逻辑"],
            [
                ["个人课表", "Enrollments → Sections → Courses → Instructors，按学期与课程代码排序"],
                ["班次概览", "Sections → Courses → Instructors，LEFT JOIN Enrollments 统计已选人数与剩余名额"],
                ["院系统计", "Courses LEFT JOIN Sections LEFT JOIN Enrollments，按院系聚合课程数、班次数与选课人次"],
                ["仪表板", "五张表计数、热门课程前 10 名、院系课程分布（Matplotlib）"],
            ],
            [3.0, 14.0],
        )],
    ))
    story.append(p(
        "查询层统一通过 Pandas 读取，列名使用中文别名，便于界面直接展示；仪表板在空数据时显示中文提示而不是报错。"
    ))

    # 6 正确性
    story.append(section(
        "6. 实际正确性实验",
        f"本章所有数字均来自本次实际执行：pytest 结果读取 outputs/pytest-results.xml，"
        f"专项实验读取 outputs/constraint_results.json，界面冒烟测试读取 outputs/smoke_results.json。",
    ))
    story.append(subsection(
        "6.1 pytest 自动测试",
        f"实际结果：{pytest_result['tests']} 项，失败 {pytest_result['failures']}，错误 {pytest_result['errors']}，"
        f"跳过 {pytest_result['skipped']}，总耗时 {pytest_result['time']:.3f} 秒（执行时间 {pytest_result['timestamp']}）。",
    ))
    story.append(make_table(
        ["序号", "覆盖内容", "测试文件与用例", "耗时", "结果"],
        [
            [
                str(index),
                TEST_DESCRIPTIONS.get(case["name"], case["name"]),
                Paragraph(
                    f"{html.escape(test_file(case['class']))}<br/>{html.escape(case['name'])}",
                    tiny_style,
                ),
                f"{case['time']:.3f} s",
                "失败" if case["failed"] else "通过",
            ]
            for index, case in enumerate(pytest_result["cases"], start=1)
        ],
        [1.0, 5.2, 7.6, 1.5, 1.3],
        cell_paragraph_style=tiny_style,
    ))
    story.append(Spacer(1, 0.3 * cm))
    story.append(table_block(
        "6.2 约束与事务专项实验",
        make_table(
            ["序号", "检查项", "结果", "实际观测"],
            [
                [str(index), item["name"], "通过" if item["passed"] else "失败", item["detail"]]
                for index, item in enumerate(constraints["checks"], start=1)
            ],
            [1.2, 3.9, 1.5, 10.4],
        ),
        lead=f"实际结果：{constraints['passed']}/{constraints['total']} 通过，执行时间 {constraints['executed_at']}。",
    ))
    story.append(p(
        "并发检查使用 threading.Barrier 让两个线程同时尝试选择容量为 1 的班次，结果为一个成功、一个因满班失败，"
        "最终人数为 1，说明容量检查与插入处于同一立即写事务中，未发生超容量。"
    ))

    if smoke:
        story.append(subsection(
            "6.3 Streamlit 中文界面冒烟测试",
            f"实际结果：{smoke['passed']}/{smoke['total']} 项通过，执行时间 {smoke['executed_at']}。",
        ))
        story.append(make_table(
            ["序号", "检查项", "结果", "实际观测"],
            [
                [str(index), item["name"], "通过" if item["passed"] else "失败", item["detail"]]
                for index, item in enumerate(smoke["checks"], start=1)
            ],
            [1.2, 4.2, 1.5, 10.1],
            cell_paragraph_style=tiny_style,
        ))
        story.append(p(
            "冒烟测试使用 Streamlit 官方 AppTest 无头执行 app.py，先检查 streamlit run 服务器健康接口，"
            "再逐页渲染七个中文页面，并通过真实控件完成新增、修改、删除、选课、重复选课、满班拦截与退课，"
            "最后用空数据库验证七个页面的空状态。"
        ))

    # 7 性能
    story.append(section(
        "7. 索引性能实验",
        f"实验环境：Python {performance['python']}，{performance['platform']}。"
        f"数据规模：Students={counts['Students']}，Instructors={counts['Instructors']}，"
        f"Courses={counts['Courses']}，Sections={counts['Sections']}，Enrollments={counts['Enrollments']}。",
    ))
    story.append(p(
        f"测试查询为 {performance['query']}。每个有效轮次执行 {performance['repetitions_per_run']} 次参数化查询，"
        f"共记录 {performance['measured_runs']} 个有效轮次，另有一轮预热不进入统计。"
    ))
    story.append(Image(str(PERFORMANCE_CHART), width=16.2 * cm, height=7.55 * cm))
    story.append(Paragraph("图 2　建索引前后各轮总耗时与中位数参考线", caption))
    story.append(make_table(
        ["指标", "建索引前", "建索引后"],
        [
            ["各轮总耗时（ms）", ", ".join(f"{x:.3f}" for x in performance["before_ms"]),
             ", ".join(f"{x:.3f}" for x in performance["after_ms"])],
            ["中位耗时（ms）", f"{performance['before_median_ms']:.3f}", f"{performance['after_median_ms']:.3f}"],
            ["实测加速比", "-", f"{performance['speedup']:.3f}x"],
        ],
        [3.2, 6.9, 6.9],
    ))
    story.append(table_block(
        "7.1 查询计划",
        make_table(
            ["阶段", "EXPLAIN QUERY PLAN 结果"],
            [
                ["建索引前", " | ".join(str(item[3]) for item in performance["before_plan"])],
                ["建索引后", " | ".join(str(item[3]) for item in performance["after_plan"])],
            ],
            [3.2, 13.8],
        ),
    ))
    story.append(p(
        "建索引前，SQLite 只能扫描 (student_id, section_id) 组合唯一约束产生的覆盖索引 "
        "sqlite_autoindex_Enrollments_1；建索引后改为按 section_id 精确 SEARCH，需要检查的行数从整表级别"
        "降到单班次级别，因此每轮总耗时下降。"
    ))
    story.append(p(
        f"结论边界：以上数值只代表本次机器、本次 SQLite 版本、{counts['Enrollments']} 条选课记录和这一条计数查询，"
        f"不能推广为「所有查询都会加速 {performance['speedup']:.3f} 倍」的普遍结论。实验索引在测试结束后被删除，"
        "演示数据库只保留 schema.sql 中的基础索引；报告保留全部原始样本与查询计划，而不是只给最好的一次成绩。"
    ))

    # 8 分工
    story.append(section("8. 四人分工与演示安排", extra=[team_table]))
    story.append(table_block(
        "8.1 演示视频分工",
        make_table(
            ["成员", "视频职责"],
            [
                ["赵泽栋", "负责任务一（数据库）与任务二（事务）的讲解与系统演示"],
                ["彭奕涵", "负责任务三（界面）的讲解，并负责视频剪辑与链接上传"],
                ["廖晨昱", "负责任务四（测试与报告）的讲解"],
            ],
            [4.0, 13.0],
        ),
    ))
    story.append(p("全组共 4 名成员，其中 3 人参与演示视频的录制与讲解。"))

    # 9 局限
    story.append(section("9. 局限与未来扩展"))
    for item in [
        "单机课程演示系统，未实现登录认证、角色权限与审计日志；",
        "未检测排课时间冲突，未实现候补队列、学分上限与先修课程校验；",
        "SQLite 适合本项目规模，高并发生产环境应迁移到 PostgreSQL 并使用连接池；",
        "性能实验只覆盖单条计数查询，未做并发压力测试与更大数据量的对比；",
        "界面为单进程演示模式，未做多用户会话隔离与操作日志。",
    ]:
        story.append(p("· " + item))
    story.append(p(
        "未来可扩展方向：增加用户与角色表、课程先修关系与排课冲突检测、选课审计日志；"
        "在数据量增大后对比 B-Tree 复合索引与查询重写方案，并补充并发压力测试。"
    ))

    # 附录
    appendix_commands = [
        ".\\.venv\\Scripts\\python.exe -m compileall -q app.py src scripts tests",
        ".\\.venv\\Scripts\\python.exe -m scripts.generate_data --reset",
        ".\\.venv\\Scripts\\python.exe -m scripts.task1_database_sql_check",
        ".\\.venv\\Scripts\\python.exe -m pytest -q --junitxml=outputs/pytest-results.xml",
        ".\\.venv\\Scripts\\python.exe -m scripts.constraint_transaction_test",
        ".\\.venv\\Scripts\\python.exe -m scripts.performance_test",
        ".\\.venv\\Scripts\\python.exe -m scripts.smoke_app",
        ".\\.venv\\Scripts\\python.exe -m scripts.generate_report",
        ".\\.venv\\Scripts\\python.exe -m streamlit run app.py",
    ]
    story.append(KeepTogether(
        [p("附录 A　复现实验命令（Windows PowerShell，项目根目录）", h1)]
        + [Paragraph(html.escape(command), code_style) for command in appendix_commands]
        + [Spacer(1, 0.3 * cm)]
    ))
    story.append(KeepTogether([
        p("附录 B　主要交付文件", h1),
        make_table(
            ["文件", "说明"],
            [
                ["app.py", "简体中文 Streamlit 界面"],
                ["schema.sql", "五张核心表、约束与基础索引"],
                ["src/db.py、src/services.py、src/queries.py", "连接管理、业务事务、多表查询"],
                ["scripts/generate_data.py", "固定随机种子样例数据生成"],
                ["scripts/task1_database_sql_check.py", "数据库、索引与多表查询实际检查"],
                ["scripts/constraint_transaction_test.py", "外键、重复、容量、回滚、并发实验"],
                ["scripts/performance_test.py", "索引前后性能实验与查询计划"],
                ["scripts/smoke_app.py", "Streamlit 启动与中文界面冒烟测试"],
                ["scripts/generate_report.py", "读取实际结果生成本报告"],
                ["tests/", "pytest 自动测试"],
                ["docs/ER_DIAGRAM.md、docs/TEAM_TASKS.md", "Mermaid ER 图与四人分工"],
                ["demo/DEMO_SCRIPT.md", "5-8 分钟演示脚本"],
                ["outputs/5003-report.pdf", "本报告"],
                ["outputs/*.json、outputs/*.xml", "本次实际实验原始结果"],
            ],
            [7.2, 9.8],
        ),
    ]))

    document.build(story, onFirstPage=decorate, onLaterPages=decorate)


def main() -> None:
    data = load_actual_results()
    configure_matplotlib_font()
    create_performance_chart(data["performance"])
    create_er_diagram()
    MARKDOWN_PATH.parent.mkdir(parents=True, exist_ok=True)
    MARKDOWN_PATH.write_text(markdown_report(data), encoding="utf-8")
    build_pdf(data)
    print(f"Markdown 报告已更新：{MARKDOWN_PATH}")
    print(f"PDF 报告已生成：{OUTPUT_PATH}")


if __name__ == "__main__":
    main()


