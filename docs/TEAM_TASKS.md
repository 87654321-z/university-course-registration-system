# 四人并行分工（两天冲刺）

> 2026-12-05 整合状态：任务一至四的代码与材料已进入最终验收阶段；实际结果为数据库与 SQL 10/10、pytest 9/9、约束与事务 5/5、界面冒烟 22/22。完整状态见 `outputs/四人任务整合与最终验收报告.md`。

## 统一协作规则

- `main` 始终保持可运行，每人使用独立功能分支（如 `feat/ui`、`feat/tx`）。
- 合并前必须运行 `.\.venv\Scripts\python.exe -m pytest -q`，不要直接修改他人负责的文件。
- 第一天结束前冻结数据库字段与表结构；第二天只修复问题、补实验、完善交付物。
- 实验结果只以 `outputs/` 下的 JSON/XML 为准，禁止手工改数或估算。

## 成员1：数据库与 SQL

负责 `schema.sql`、`src/db.py`、`src/queries.py`、`scripts/generate_data.py`。

- 检查主键、外键、唯一约束、删除策略（RESTRICT / CASCADE）和基础索引。
- 维护数据字典与 ER 图（`docs/ER_DIAGRAM.md`），保证与建表语句一致。
- 准备三条多表查询并说明 `JOIN`、`LEFT JOIN` 与聚合逻辑。
- 运行数据生成器，核对五张表数量：600 / 40 / 50 / 100 / 4000。
- 为报告第 3 章（数据库设计与 ER 图）提供内容。

## 成员2：后端业务与事务

负责 `src/services.py` 与相关测试。

- 完成 CRUD、选课、退课和中文业务异常。
- 保证容量检查与插入处于同一个 `BEGIN IMMEDIATE` 事务，异常一律回滚。
- 校验“修改班次容量不得低于已选人数”，防止事务不变量被破坏。
- 验证重复选课、满班、外键与回滚，并解释并发情况下为何不会超容量。
- 为报告第 4 章（事务与并发控制）提供内容。

## 成员3：Streamlit 界面

负责 `app.py`。

- 检查全部控件、菜单、错误与提示均为简体中文。
- 打通学生、教师、课程、班次、选退课完整演示路径，成功操作显示中文提示。
- 处理空数据状态、表格宽度、指标卡与 Matplotlib 图表（Agg 后端，避免后台线程 GUI 报错）。
- 运行 `python -m scripts.smoke_app`，确认 22 项界面检查通过。

## 成员4：测试、实验与报告

负责 `tests/`、`scripts/`（实验与报告）、`demo/`、`outputs/`。

- 运行 pytest、约束/事务实验、索引性能实验与冒烟测试，保留 JSON/XML 原始结果。
- 生成 `outputs/XXXX-report.pdf`，逐页检查页码、中文字体、图表、表格与数值一致性。
- 组织 5-8 分钟演示（目标 7 分钟）并记录每位成员的讲解内容。
- 维护 README 与提交清单，确认交付物齐全。

## 时间安排

| 时间 | 共同里程碑 | 负责成员 |
|---|---|---|
| 第1天 09:00-12:00 | 环境可运行，schema 冻结，样例数据可生成 | 成员1、成员2 |
| 第1天 13:00-18:00 | CRUD、选退课、多表查询和基础 UI 打通 | 成员2、成员3 |
| 第1天晚间 | 合并、跑测试、登记问题，不再加大功能 | 全体 |
| 第2天 09:00-12:00 | 修复核心问题，完成正确性与性能实验 | 成员2、成员4 |
| 第2天 13:00-16:00 | 生成报告、README、ER 图和演示材料 | 成员1、成员4 |
| 第2天 16:00-18:00 | 全流程彩排，最终提交与仓库检查 | 全体 |

## 提交前验收清单

| 检查项 | 命令 / 位置 | 期望 |
|---|---|---|
| 依赖与虚拟环境 | `.\.venv\Scripts\python.exe --version` | 能输出版本号 |
| 编译检查 | `python -m compileall -q app.py src scripts tests` | 无输出、退出码 0 |
| 数据库与 SQL | `python -m scripts.task1_database_sql_check` | 10/10 通过 |
| 自动测试 | `python -m pytest -q --junitxml=outputs/pytest-results.xml` | 9 passed |
| 约束与事务 | `python -m scripts.constraint_transaction_test` | 5/5 通过 |
| 并发容量 | 同上，检查“并发容量安全”一项 | 一个成功、一个满班，人数为 1 |
| 界面冒烟 | `python -m scripts.smoke_app` | 22/22 通过 |
| 性能实验 | `python -m scripts.performance_test` | 生成 JSON 与查询计划 |
| 报告 | `python -m scripts.generate_report` | `outputs/XXXX-report.pdf` |
| 文档 | README、ER 图、分工、演示脚本 | 与实际实现一致 |
| Git | `git status`、`git log --oneline` | 工作区干净、有提交记录 |

