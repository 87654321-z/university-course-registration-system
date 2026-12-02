# ER 图与关系说明

```mermaid
erDiagram
    Students ||--o{ Enrollments : "进行选课"
    Sections ||--o{ Enrollments : "包含选课"
    Courses ||--o{ Sections : "开设"
    Instructors ||--o{ Sections : "教授"

    Students {
        INTEGER student_id PK
        TEXT student_no UK
        TEXT name
        TEXT major
        INTEGER year
        TEXT email UK
    }

    Instructors {
        INTEGER instructor_id PK
        TEXT employee_no UK
        TEXT name
        TEXT department
        TEXT email UK
    }

    Courses {
        INTEGER course_id PK
        TEXT course_code UK
        TEXT title
        INTEGER credits
        TEXT department
    }

    Sections {
        INTEGER section_id PK
        INTEGER course_id FK
        INTEGER instructor_id FK
        TEXT term
        TEXT section_no
        INTEGER capacity
        TEXT schedule
        TEXT room
    }

    Enrollments {
        INTEGER enrollment_id PK
        INTEGER student_id FK
        INTEGER section_id FK
        TEXT enrolled_at
    }
```

## 关系说明

| 关系 | 基数 | 说明 |
|---|---|---|
| Instructors — Sections | 1:N | 一个教师可教授多个开课班次，一个班次只对应一位教师 |
| Courses — Sections | 1:N | 一门课程可在不同学期或班号开设多个班次 |
| Students — Enrollments | 1:N | 一个学生可以有多条选课记录 |
| Sections — Enrollments | 1:N | 一个班次包含多条学生选课记录 |
| Students — Sections | M:N | 通过 Enrollments 联系表拆解，附带选课时间 |

## 关键约束

- 学生学号、教师工号、课程代码以及各自邮箱唯一。
- 同一课程、学期与班号唯一（`UNIQUE (course_id, term, section_no)`）。
- 同一学生不能重复选择同一班次（`UNIQUE (student_id, section_id)`）。
- 年级、学分和容量使用行内 `CHECK`：`year` 1-8、`credits` 1-10、`capacity > 0`。
- 删除策略：课程、教师被班次引用时 `ON DELETE RESTRICT`；删除学生或班次时级联删除其选课记录。
- 容量上限是跨行规则，由 `BEGIN IMMEDIATE` 事务安全保证，不使用跨行 `CHECK`。
- 每个连接都执行 `PRAGMA foreign_keys = ON`，外键检查不会因连接不同而失效。

PDF 版 ER 图见 `outputs/XXXX-report.pdf` 图 1（由 `scripts/generate_report.py` 依据本节结构生成）。
