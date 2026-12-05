# 大学课程选课与数据库管理系统 项目报告

> 性能实验时间：2026-12-05T13:26:34+08:00
> 约束与事务实验时间：2026-12-05T13:26:50+08:00
> pytest 执行时间：2026-12-05T13:26:49.285062+08:00

## 摘要

本项目使用 Python、Streamlit、SQLite、Pandas 和 Matplotlib 实现大学课程选课与数据库管理系统。系统以 Students、Instructors、Courses、Sections、Enrollments 五张核心表建模，支持基础数据维护、并发安全的选课与退课、多表联查和统计仪表板，并提供固定随机种子的样例数据生成、自动测试与索引性能实验。

本次实际运行结果：pytest 9 项全部通过，耗时 1.160 秒；约束与事务专项实验 5/5 通过，并发场景未发生超容量；索引实验在 4000 条选课记录上执行，每轮 2000 次查询，单轮中位耗时由 316.893 ms 降至 99.805 ms，实测加速比 3.175x。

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
| Students | student_id | INTEGER | 主键，自增 | 学生内部编号 |
| Students | student_no | TEXT | 非空、唯一 | 学号 |
| Students | name | TEXT | 非空 | 姓名 |
| Students | major | TEXT | 非空 | 专业 |
| Students | year | INTEGER | 非空、CHECK 1-8 | 年级 |
| Students | email | TEXT | 非空、唯一 | 邮箱 |
| Instructors | instructor_id | INTEGER | 主键，自增 | 教师内部编号 |
| Instructors | employee_no | TEXT | 非空、唯一 | 工号 |
| Instructors | name | TEXT | 非空 | 姓名 |
| Instructors | department | TEXT | 非空 | 所属院系 |
| Instructors | email | TEXT | 非空、唯一 | 邮箱 |
| Courses | course_id | INTEGER | 主键，自增 | 课程内部编号 |
| Courses | course_code | TEXT | 非空、唯一 | 课程代码 |
| Courses | title | TEXT | 非空 | 课程名称 |
| Courses | credits | INTEGER | 非空、CHECK 1-10 | 学分 |
| Courses | department | TEXT | 非空 | 开课院系 |
| Sections | section_id | INTEGER | 主键，自增 | 班次内部编号 |
| Sections | course_id | INTEGER | 非空、外键 Courses | 所开课程 |
| Sections | instructor_id | INTEGER | 非空、外键 Instructors | 授课教师 |
| Sections | term | TEXT | 非空、组合唯一 | 学期 |
| Sections | section_no | TEXT | 非空、组合唯一 | 班号 |
| Sections | capacity | INTEGER | 非空、CHECK > 0 | 容量上限 |
| Sections | schedule | TEXT | 非空 | 上课时间 |
| Sections | room | TEXT | 非空 | 教室 |
| Enrollments | enrollment_id | INTEGER | 主键，自增 | 选课记录编号 |
| Enrollments | student_id | INTEGER | 非空、外键 Students | 选课学生 |
| Enrollments | section_id | INTEGER | 非空、外键 Sections | 所选班次 |
| Enrollments | enrolled_at | TEXT | 非空、默认当前时间 | 选课时间 |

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

实际结果：9 项，失败 0，错误 0，跳过 0，总耗时 1.160 秒。

| 序号 | 覆盖内容 | 用例 | 耗时 | 结果 |
|---|---|---|---|---|
| 1 | CRUD 与多表查询（班次余量、个人课表） | `tests/test_crud_queries.py`<br>`test_crud_and_multitable_queries` | 0.087 s | 通过 |
| 2 | 容量不得小于已选人数 | `tests/test_integrity_rules.py`<br>`test_capacity_cannot_shrink_below_enrolled` | 0.095 s | 通过 |
| 3 | 唯一约束与引用保护的友好提示 | `tests/test_integrity_rules.py`<br>`test_unique_and_reference_errors_are_friendly` | 0.083 s | 通过 |
| 4 | 学生、课程与修改操作的必填字段校验 | `tests/test_integrity_rules.py`<br>`test_required_text_fields_reject_blank_values` | 0.088 s | 通过 |
| 5 | 删除学生级联删除选课记录 | `tests/test_integrity_rules.py`<br>`test_delete_student_cascades_enrollments` | 0.088 s | 通过 |
| 6 | 空数据库查询不崩溃 | `tests/test_integrity_rules.py`<br>`test_empty_database_queries_are_safe` | 0.050 s | 通过 |
| 7 | 选课、重复选课、容量限制与退课 | `tests/test_services.py`<br>`test_enroll_duplicate_capacity_and_drop` | 0.076 s | 通过 |
| 8 | 并发选课不超容量 | `tests/test_services.py`<br>`test_concurrent_enrollment_never_exceeds_capacity` | 0.058 s | 通过 |
| 9 | 外键约束与事务回滚 | `tests/test_services.py`<br>`test_foreign_key_and_transaction_rollback` | 0.054 s | 通过 |

### 6.2 约束与事务专项实验

实际结果：5/5 通过，执行时间 2026-12-05T13:26:50+08:00。

| 序号 | 检查项 | 结果 | 实际观测 |
|---|---|---|---|
| 1 | 外键约束 | 通过 | 不存在的学生被拒绝 |
| 2 | 重复选课防护 | 通过 | 重复请求被业务层拒绝 |
| 3 | 容量限制 | 通过 | 满班后新选课被拒绝 |
| 4 | 事务回滚 | 通过 | 回滚前后记录数均为 1 |
| 5 | 并发容量安全 | 通过 | 结果=['full', 'success']，最终人数=1 |

### 6.3 Streamlit 中文界面冒烟测试

执行脚本：`python -m scripts.smoke_app`，结果文件 `outputs/smoke_results.json`。

实际结果：22/22 项通过，执行时间 2026-12-05T18:10:35+08:00。

| 序号 | 检查项 | 结果 | 实际观测 |
|---|---|---|---|
| 1 | Streamlit 服务器启动 | 通过 | 健康检查 /_stcore/health 返回 ok |
| 2 | 首页渲染 | 通过 | 页面标题：大学课程选课与数据库管理系统 |
| 3 | 侧边栏菜单为简体中文 | 通过 | 菜单：统计仪表板 / 学生管理 / 教师管理 / 课程管理 / 开课班次管理 / 选课与退课 / 多表查询 |
| 4 | 仪表板指标与数据库一致 | 通过 | 指标={'学生': 40, '教师': 8, '课程': 12, '开课班次': 20, '选课记录': 120}，实际={'Students': 40, 'Instructors': 8, 'Courses': 12, 'Sections': 20, 'Enrollments': 120} |
| 5 | 七个页面均可打开 | 通过 | 统计仪表板、学生管理、教师管理、课程管理、开课班次管理、选课与退课、多表查询 |
| 6 | 基础列表表头为简体中文 | 通过 | 表头={'学生管理': ['学生ID', '学号', '姓名', '专业', '年级', '邮箱'], '教师管理': ['教师ID', '工号', '姓名', '院系', '邮箱'], '课程管理': ['课程ID', '课程代码', '课程名称', '学分', '开课院系']} |
| 7 | 新增学生并显示成功提示 | 通过 | 学生数 40 -> 41，提示=操作成功 |
| 8 | 修改学生专业 | 通过 | 数据库中的专业：数据科学 |
| 9 | 删除学生 | 通过 | 学生数恢复为 40 |
| 10 | 课程新增、修改、删除 | 通过 | 课程数 12 -> 13 -> 12，修改后名称：演示课程（已修改） |
| 11 | 教师新增、修改、删除 | 通过 | 教师数 8 -> 9 -> 8，修改后院系：数学学院 |
| 12 | 班次新增、修改容量、删除 | 通过 | 班次数 20 -> 21 -> 20，修改后容量：8 |
| 13 | 容量低于已选人数被拒绝 | 通过 | 班次 16 已选 10 人，容量 60 未被改小；界面提示：容量不能小于当前已选人数（10 人） |
| 14 | 正常选课 | 通过 | 选课记录 120 -> 121 |
| 15 | 重复选课提示 | 通过 | 界面提示：不能重复选择同一班次 |
| 16 | 满班拦截提示 | 通过 | 界面提示：该班次人数已满 |
| 17 | 退课 | 通过 | 选课记录 121 -> 120 |
| 18 | 多表查询三种模式 | 通过 | 班次容量与教师、学生课表、院系选课统计 |
| 19 | 仪表板图表渲染 | 通过 | Matplotlib 实际生成图表 2 张，未关闭图表 0 张 |
| 20 | 空数据状态不崩溃 | 通过 | 七页均正常显示空状态 |
| 21 | 空白学生表单被拒绝 | 通过 | 提示=['学号不能为空']，学生记录数=0 |
| 22 | 空白课程表单被拒绝 | 通过 | 提示=['课程代码不能为空']，课程记录数=0 |

## 7. 索引性能实验

### 7.1 实验环境与数据规模

- 环境：Python 3.14.6，Windows-11-10.0.26300-SP0
- 数据规模：Students=600，Instructors=40，Courses=50，Sections=100，Enrollments=4000
- 查询：`SELECT COUNT(*) FROM Enrollments WHERE section_id = ?`
- 每轮查询次数：2000，有效轮数：6（另有一轮预热，不进入统计）

### 7.2 实测结果

| 指标 | 建索引前 | 建索引后 |
|---|---|---|
| 各轮总耗时（ms） | 313.793, 310.714, 311.332, 323.820, 319.993, 334.048 | 98.026, 99.953, 102.005, 99.657, 93.009, 101.450 |
| 中位耗时（ms） | 316.893 | 99.805 |
| 实测加速比 | - | 3.175x |

### 7.3 查询计划

- 建索引前：`SCAN Enrollments USING COVERING INDEX sqlite_autoindex_Enrollments_1`
- 建索引后：`SEARCH Enrollments USING COVERING INDEX idx_enrollments_section_status_test (section_id=?)`

结论只适用于本次机器、SQLite 版本、4000 条选课记录和这一条查询：建索引前只能扫描 `sqlite_autoindex_Enrollments_1` 覆盖索引，建索引后改为按 `section_id` 精确 `SEARCH`。该实验索引在测试结束后被删除，演示数据库只保留基础索引。这不代表所有查询或更大数据量下的普遍性能结论。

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
.\.venv\Scripts\python.exe -m compileall -q app.py src scripts tests
.\.venv\Scripts\python.exe -m scripts.generate_data --reset
.\.venv\Scripts\python.exe -m scripts.task1_database_sql_check
.\.venv\Scripts\python.exe -m pytest -q --junitxml=outputs/pytest-results.xml
.\.venv\Scripts\python.exe -m scripts.constraint_transaction_test
.\.venv\Scripts\python.exe -m scripts.performance_test
.\.venv\Scripts\python.exe -m scripts.smoke_app
.\.venv\Scripts\python.exe -m scripts.generate_report
.\.venv\Scripts\python.exe -m streamlit run app.py
```
