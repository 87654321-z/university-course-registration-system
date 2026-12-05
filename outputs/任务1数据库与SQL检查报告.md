# 任务 1：数据库与 SQL 实际检查报告

> 本报告由 `python -m scripts.task1_database_sql_check` 实际执行生成，不含估算或伪造数据。

- 执行时间：2026-12-05T13:26:51+08:00
- 固定随机种子：20261202
- 检查结果：**10/10 通过**
- 临时数据库：检查结束后自动删除，不改动演示数据库

| 序号 | 检查项 | 结果 | 实际证据 |
|---:|---|---|---|
| 1 | 五张核心表数量 | 通过 | 实际={'Students': 600, 'Instructors': 40, 'Courses': 50, 'Sections': 100, 'Enrollments': 4000} |
| 2 | 数据库完整性 | 通过 | PRAGMA integrity_check=ok |
| 3 | 外键功能开启 | 通过 | PRAGMA foreign_keys=1 |
| 4 | 外键一致性 | 通过 | foreign_key_check=0 条，孤立选课=0 条 |
| 5 | 表结构字段 | 通过 | 五表字段={'Students': ['student_id', 'student_no', 'name', 'major', 'year', 'email'], 'Instructors': ['instructor_id', 'employee_no', 'name', 'department', 'email'], 'Courses': ['course_id', 'course_code', 'title', 'credits', 'department'], 'Sections': ['section_id', 'course_id', 'instructor_id', 'term', 'section_no', 'capacity', 'schedule', 'room'], 'Enrollments': ['enrollment_id', 'student_id', 'section_id', 'enrolled_at']} |
| 6 | 基础索引 | 通过 | 预期=['idx_courses_department', 'idx_enrollments_student', 'idx_sections_term']，实际显式索引=['idx_courses_department', 'idx_enrollments_student', 'idx_sections_term'] |
| 7 | 班次容量不变量 | 通过 | 超容量班次=0 |
| 8 | 班次-课程-教师-选课聚合查询 | 通过 | 返回=100 行，最小剩余名额=4 |
| 9 | 学生课表多表查询 | 通过 | 学生ID=1，返回=9 行，字段=['课程代码', '课程名称', '学分', '学期', '班号', '教师', '上课时间', '教室', '选课时间'] |
| 10 | 仪表板聚合查询 | 通过 | 指标={'学生': 600, '教师': 40, '课程': 50, '开课班次': 100, '选课记录': 4000}，热门课程=10 行，院系=5 行 |

## 结论

五张核心表、主外键关系、基础索引、容量不变量、三类多表查询和 600/40/50/100/4000 样例数据均已用独立临时数据库验证。详细原始结果见 `outputs/task1_database_sql_results.json`。
