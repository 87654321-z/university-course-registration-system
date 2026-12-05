# 大学课程选课与数据库管理系统

数据库课程项目 Track 1。技术栈为 Python、Streamlit、SQLite、Pandas 和 Matplotlib，所有界面控件、菜单、错误信息和提示均为简体中文。

## 功能概览

- 五张核心表：`Students`、`Instructors`、`Courses`、`Sections`、`Enrollments`
- 学生、教师、课程、开课班次的新增、修改、删除和查询
- 选课、退课，重复选课与满班均有中文友好提示
- 容量检查与插入在同一个 `BEGIN IMMEDIATE` 事务内完成，任何异常回滚
- 修改班次容量时校验“容量不得小于已选人数”
- 多表联查：个人课表、班次教师与余量、院系选课统计
- 统计仪表板：核心数量、热门课程前 10 名、院系课程分布
- 固定随机种子的样例数据生成器（600 学生 / 40 教师 / 50 课程 / 100 班次 / 4000 选课）
- 索引前后性能实验与查询计划记录
- 外键、唯一约束、容量、回滚和并发安全测试
- 10 页 PDF 报告、Mermaid ER 图、四人分工和 5-8 分钟演示脚本

## 环境准备（Windows PowerShell）

从 GitHub 克隆后先在项目目录创建独立虚拟环境；`.venv` 属于本机文件，不会提交到仓库：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r requirements.txt
.\.venv\Scripts\python.exe --version
```

## 运行系统

```powershell
.\.venv\Scripts\python.exe -m scripts.generate_data --reset
.\.venv\Scripts\python.exe -m streamlit run app.py
```

浏览器会自动打开 `http://localhost:8501`。数据库默认位于 `data/university.db`，可用环境变量 `UNIVERSITY_DB_PATH` 指向其他文件。

若数据库为空，系统首次打开时会使用固定随机种子自动生成 600/40/50/100/4000 演示数据；因此本地解压运行或部署到 Streamlit Community Cloud 后都能直接看到完整界面。测试空数据库状态时可设置环境变量 `UNIVERSITY_SKIP_AUTO_SEED=1`。

侧边栏七个页面：统计仪表板、学生管理、教师管理、课程管理、开课班次管理、选课与退课、多表查询。

## 测试与实验

```powershell
.\.venv\Scripts\python.exe -m compileall -q app.py src scripts tests
.\.venv\Scripts\python.exe -m scripts.task1_database_sql_check
.\.venv\Scripts\python.exe -m pytest -q --junitxml=outputs/pytest-results.xml
.\.venv\Scripts\python.exe -m scripts.constraint_transaction_test
.\.venv\Scripts\python.exe -m scripts.performance_test
.\.venv\Scripts\python.exe -m scripts.smoke_app
```

| 脚本 | 作用 | 结果文件 |
|---|---|---|
| `scripts/task1_database_sql_check` | 在独立临时库验证五表结构、索引、完整性、固定规模数据及三类多表查询 | `outputs/task1_database_sql_results.json`、`outputs/任务1数据库与SQL检查报告.md` |
| `pytest` | 9 项自动测试：CRUD、多表查询、选退课、唯一与引用约束、必填字段、容量下限、级联删除、空库查询、并发与回滚 | `outputs/pytest-results.xml` |
| `scripts/constraint_transaction_test` | 外键、重复选课、容量、事务回滚、双线程并发容量安全 | `outputs/constraint_results.json` |
| `scripts/performance_test` | 索引前后各 6 轮、每轮 2000 次参数化查询，含查询计划 | `outputs/performance_results.json` |
| `scripts/smoke_app` | 真实启动 Streamlit 服务器 + AppTest 无头走通七个页面，覆盖中文表头、四类实体增改删、选退课、容量拦截、必填校验与空数据状态（22 项检查） | `outputs/smoke_results.json` |

冒烟测试使用临时数据库，不会改动 `data/university.db`。

## 生成报告

```powershell
.\.venv\Scripts\python.exe -m scripts.generate_report
```

输出 `outputs/XXXX-report.pdf`（10 页，含 ER 图与性能图）并更新 `report/XXXX-report.md`。报告生成器只接受标记为 `actual` 的实验文件；文件缺失、pytest 有失败或专项实验未全部通过时直接报错退出，不会生成虚构数据。PDF 使用嵌入的微软雅黑子集，中文不会出现方框。

## 数据库设计

完整建表语句见 `schema.sql`，ER 图见 `docs/ER_DIAGRAM.md`。

| 表 | 主键 | 关键约束 |
|---|---|---|
| Students | student_id | student_no、email 唯一；year 1-8 |
| Instructors | instructor_id | employee_no、email 唯一 |
| Courses | course_id | course_code 唯一；credits 1-10 |
| Sections | section_id | course_id、instructor_id 外键；课程+学期+班号唯一；capacity > 0 |
| Enrollments | enrollment_id | student_id、section_id 外键；两列组合唯一 |

容量是跨行聚合规则，不能用简单 `CHECK` 表达。选课流程：

1. 执行 `BEGIN IMMEDIATE` 取得写锁；
2. 同一事务内验证学生、班次是否存在；
3. 同一事务内检查是否重复选课；
4. 同一事务内统计已选人数并与容量比较；
5. 未满才插入，成功提交；任何异常回滚。

因此两个并发请求不会同时读到旧人数造成超容量。

## 项目结构

```text
.
├─ app.py                           Streamlit 中文界面
├─ schema.sql                       五张核心表、约束与基础索引
├─ requirements.txt
├─ src/
│  ├─ db.py                         连接管理（with 结束即关闭句柄）
│  ├─ services.py                   CRUD 与安全选退课事务
│  └─ queries.py                    多表查询与仪表板数据
├─ scripts/
│  ├─ generate_data.py              固定种子样例数据
│  ├─ task1_database_sql_check.py   数据库结构、索引与多表查询实际检查
│  ├─ constraint_transaction_test.py 约束/事务/并发实验
│  ├─ performance_test.py           索引性能实验
│  ├─ smoke_app.py                  启动与中文界面冒烟测试
│  └─ generate_report.py            从实际结果生成 Markdown 与 PDF
├─ tests/                           pytest 自动测试
├─ docs/                            ER 图与四人分工
├─ demo/                            演示脚本
├─ report/                          Markdown 报告
└─ outputs/                         实验结果与最终 PDF
```

## Git 仓库

私有仓库已发布到 `main` 分支：<https://github.com/87654321-z/university-course-registration-system>

```powershell
git log --oneline
git status
```

已有协作者在自己的功能分支完成修改后，推送并创建 Pull Request：

```powershell
git switch -c feat/<任务名>
git push -u origin feat/<任务名>
```

不要提交 `.venv/`、`__pycache__/`、`data/*.db`、`work/`；`outputs/` 中的 PDF 与实验 JSON/XML 作为交付证据保留。

## 已知边界

- 单机课程演示系统，不包含登录、角色权限、排课冲突检测或生产级审计。
- SQLite 适合本项目规模；高并发生产环境应迁移到 PostgreSQL。
- 删除学生会级联删除其选课；课程和教师被班次引用时禁止删除。
- 性能结论仅代表本次机器、SQLite 版本、4000 条选课记录和该条计数查询。

