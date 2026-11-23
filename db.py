"""SQLite persistence for the student attendance app.

The module deliberately keeps every query small and parameterised.  A fresh
connection is opened for each operation because Streamlit may rerun a script
from any of several threads.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import bcrypt

APP_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = APP_DIR / "data" / "attendance.db"
DB_PATH = Path(os.environ.get("ATTENDANCE_DB_PATH", str(DEFAULT_DB_PATH))).expanduser()

BCRYPT_ROUNDS = 12


class DuplicateStudentCode(Exception):
    """Raised when a student code has already been enrolled."""


class DuplicateUserId(Exception):
    """Raised when an ID number is already used by another account."""


class AccountError(Exception):
    """Raised when an account cannot be created with the supplied details."""


class DuplicateSubjectCode(Exception):
    """Raised when a subject code has already been used."""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Yield a transactional connection and always close it afterwards."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    """Create the schema and seed the requested default administrator once."""
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                photo BLOB,
                face_encoding BLOB,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS attendance_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'present',
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                UNIQUE (student_id, date)
            );

            CREATE INDEX IF NOT EXISTS idx_attendance_date
                ON attendance_logs (date, time);
            CREATE INDEX IF NOT EXISTS idx_attendance_student
                ON attendance_logs (student_id);

            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS enrollments (
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                PRIMARY KEY (subject_id, student_id)
            );

            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                scheduled_time TEXT NOT NULL DEFAULT '',
                announcement TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS exams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                exam_date TEXT NOT NULL,
                announcement TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS quiz_scores (
                quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                score REAL NOT NULL,
                max_score REAL NOT NULL DEFAULT 100,
                PRIMARY KEY (quiz_id, student_id)
            );

            CREATE TABLE IF NOT EXISTS exam_scores (
                exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                score REAL NOT NULL,
                max_score REAL NOT NULL DEFAULT 100,
                PRIMARY KEY (exam_id, student_id)
            );

            CREATE TABLE IF NOT EXISTS grades (
                student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                period TEXT NOT NULL CHECK (period IN ('Prelim', 'Midterm', 'Final')),
                score REAL NOT NULL,
                max_score REAL NOT NULL DEFAULT 100,
                PRIMARY KEY (student_id, subject_id, period)
            );

            CREATE INDEX IF NOT EXISTS idx_enrollments_student
                ON enrollments (student_id);
            CREATE INDEX IF NOT EXISTS idx_enrollments_subject
                ON enrollments (subject_id);
            CREATE INDEX IF NOT EXISTS idx_announcements_subject
                ON announcements (subject_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_quizzes_subject
                ON quizzes (subject_id, scheduled_date);
            CREATE INDEX IF NOT EXISTS idx_exams_subject
                ON exams (subject_id, exam_date);
            """
        )

        # Existing databases predate roles/subjects.  Add columns in place so
        # the app can be upgraded without deleting attendance history.
        user_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if "role" not in user_columns:
            connection.execute(
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'"
            )
        if "full_name" not in user_columns:
            connection.execute(
                "ALTER TABLE users ADD COLUMN full_name TEXT NOT NULL DEFAULT ''"
            )
        if "student_id" not in user_columns:
            connection.execute(
                "ALTER TABLE users ADD COLUMN student_id INTEGER "
                "REFERENCES students(id) ON DELETE CASCADE"
            )
        if "created_at" not in user_columns:
            # SQLite only permits constant defaults on ALTER TABLE, so backfill
            # the timestamp instead of declaring CURRENT_TIMESTAMP as default.
            connection.execute("ALTER TABLE users ADD COLUMN created_at TEXT")
            connection.execute(
                "UPDATE users SET created_at = CURRENT_TIMESTAMP "
                "WHERE created_at IS NULL OR created_at = ''"
            )

        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_student_account
                ON users (student_id) WHERE student_id IS NOT NULL
            """
        )
        connection.execute(
            "UPDATE users SET full_name = 'Administrator' "
            "WHERE role = 'admin' AND (full_name = '' OR full_name IS NULL)"
        )

        admin_username = os.environ.get("ATTENDANCE_ADMIN_USERNAME", "admin")
        admin_exists = connection.execute(
            "SELECT 1 FROM users WHERE username = ?", (admin_username,)
        ).fetchone()
        if not admin_exists:
            password = os.environ.get("ATTENDANCE_ADMIN_PASSWORD", "admin123")
            connection.execute(
                """
                INSERT INTO users (username, password_hash, role, full_name, created_at)
                VALUES (?, ?, 'admin', 'Administrator', CURRENT_TIMESTAMP)
                """,
                (admin_username, _hash_password(password)),
            )


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------


def _hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")
    if len(password_bytes) > 72:
        raise ValueError("bcrypt accepts passwords of at most 72 UTF-8 bytes.")
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode(
        "utf-8"
    )


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def today_iso() -> str:
    """Return the local calendar date in ISO format."""
    return datetime.now().date().isoformat()


def current_time_iso() -> str:
    """Return the local wall-clock time ready for display or storage."""
    return datetime.now().strftime("%H:%M:%S")


def format_time(value: str | None) -> str:
    """Render a stored ``HH:MM:SS`` value as ``08:32 AM``."""
    if not value:
        return ""
    try:
        return datetime.strptime(value, "%H:%M:%S").strftime("%I:%M %p")
    except ValueError:
        return value


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


def authenticate_user(username: str, password: str) -> dict[str, Any] | None:
    """Return the matching user, or ``None`` for invalid credentials."""
    username = username.strip()
    if not username or not password:
        return None
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT id, username, password_hash, role, full_name, student_id
            FROM users WHERE username = ?
            """,
            (username,),
        ).fetchone()
    if row is None:
        return None
    try:
        valid = bcrypt.checkpw(
            password.encode("utf-8"), row["password_hash"].encode("utf-8")
        )
    except (ValueError, TypeError):
        return None
    if not valid:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"] or "admin",
        "full_name": row["full_name"] or row["username"],
        "student_id": row["student_id"],
    }


# ---------------------------------------------------------------------------
# Accounts and access scope
# ---------------------------------------------------------------------------


def _role(user: dict[str, Any] | None) -> str:
    if not user:
        return "admin"
    return str(user.get("role") or "admin")


def _scope_id(user: dict[str, Any] | None, key: str) -> int:
    """Read an id from a user dict; missing and None both mean "no id"."""
    return int((user or {}).get(key) or 0)


def create_account(
    username: str,
    password: str,
    role: str,
    full_name: str = "",
    student_id: int | None = None,
) -> int:
    """Create a teacher or student login keyed by an ID number.

    For students the ID number is their roster ID. If no roster student with
    that ID exists yet, one is created automatically (without a face photo,
    which can be added later on the Students page).
    """
    clean_username = username.strip()
    clean_name = full_name.strip()
    if role not in {"teacher", "student"}:
        raise AccountError("Only teacher and student accounts can be created here.")
    if not clean_username:
        raise AccountError(
            "A student ID number is required."
            if role == "student"
            else "A teacher ID number is required."
        )
    if not clean_name:
        raise AccountError("A full name is required.")
    if len(password) < 6:
        raise AccountError("Use a password of at least 6 characters.")

    try:
        with _connect() as connection:
            if role == "student":
                if student_id is not None:
                    exists = connection.execute(
                        "SELECT 1 FROM students WHERE id = ?", (int(student_id),)
                    ).fetchone()
                    if exists is None:
                        raise AccountError("That roster student no longer exists.")
                else:
                    # Match an existing roster ID, or create the record now so
                    # the admin only has to enter the ID number and password.
                    existing = connection.execute(
                        "SELECT id, name FROM students WHERE student_code = ?",
                        (clean_username,),
                    ).fetchone()
                    if existing:
                        student_id = int(existing["id"])
                        clean_name = existing["name"] or clean_name
                    else:
                        roster_cursor = connection.execute(
                            "INSERT INTO students (student_code, name) VALUES (?, ?)",
                            (clean_username, clean_name),
                        )
                        student_id = int(roster_cursor.lastrowid)
            cursor = connection.execute(
                """
                INSERT INTO users
                    (username, password_hash, role, full_name, student_id, created_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    clean_username,
                    _hash_password(password),
                    role,
                    clean_name,
                    int(student_id) if role == "student" else None,
                ),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        message = str(exc).lower()
        if "student_id" in message:
            raise AccountError("That student already has a login account.") from exc
        raise DuplicateUserId(clean_username) from exc


def list_accounts(role: str | None = None) -> list[dict[str, Any]]:
    """Return accounts with the linked roster student's name and ID."""
    query = """
        SELECT
            u.id, u.username, u.role, u.full_name, u.student_id, u.created_at,
            s.student_code, s.name AS student_name
        FROM users AS u
        LEFT JOIN students AS s ON s.id = u.student_id
    """
    params: tuple[Any, ...] = ()
    if role:
        query += " WHERE u.role = ?"
        params = (role,)
    query += " ORDER BY u.role, u.full_name COLLATE NOCASE, u.username"
    with _connect() as connection:
        rows = connection.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def get_user(user_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT id, username, role, full_name, student_id
            FROM users WHERE id = ?
            """,
            (int(user_id),),
        ).fetchone()
    return _row_to_dict(row)


def reset_password(user_id: int, password: str) -> None:
    if len(password) < 6:
        raise AccountError("Use a password of at least 6 characters.")
    with _connect() as connection:
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (_hash_password(password), int(user_id)),
        )


def delete_account(user_id: int) -> bool:
    """Delete a non-admin account.  Student data is kept in the roster."""
    account = get_user(int(user_id))
    if account is None or account["role"] == "admin":
        return False
    with _connect() as connection:
        cursor = connection.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
    return cursor.rowcount > 0


def list_teachers() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, username, full_name
            FROM users WHERE role = 'teacher'
            ORDER BY full_name COLLATE NOCASE, username
            """
        ).fetchall()
    return [dict(row) for row in rows]


def student_ids_for_user(user: dict[str, Any] | None) -> list[int]:
    """Return the roster IDs this account is allowed to see."""
    role = _role(user)
    if role == "student":
        student_id = (user or {}).get("student_id")
        return [int(student_id)] if student_id else []
    with _connect() as connection:
        if role == "teacher":
            rows = connection.execute(
                """
                SELECT DISTINCT e.student_id
                FROM enrollments AS e
                JOIN subjects AS s ON s.id = e.subject_id
                WHERE s.teacher_id = ?
                """,
                (_scope_id(user, "id"),),
            ).fetchall()
        else:
            rows = connection.execute("SELECT id FROM students").fetchall()
    return [int(row["student_id"] if role == "teacher" else row["id"]) for row in rows]


def can_access_student(user: dict[str, Any] | None, student_id: int) -> bool:
    return int(student_id) in set(student_ids_for_user(user))


# ---------------------------------------------------------------------------
# Students
# ---------------------------------------------------------------------------


def count_students(search: str = "") -> int:
    """Count students, optionally narrowing the result by name or code."""
    query = "SELECT COUNT(*) AS total FROM students"
    params: tuple[Any, ...] = ()
    if search.strip():
        query += " WHERE name LIKE ? COLLATE NOCASE OR student_code LIKE ? COLLATE NOCASE"
        pattern = f"%{search.strip()}%"
        params = (pattern, pattern)
    with _connect() as connection:
        row = connection.execute(query, params).fetchone()
    return int(row["total"]) if row else 0


def list_students_with_status(
    attendance_date: str,
    search: str = "",
    limit: int = 6,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return one page of students together with today's attendance state."""
    query = """
        SELECT
            s.id,
            s.student_code,
            s.name,
            s.photo,
            s.created_at,
            CASE WHEN a.id IS NULL THEN 'absent' ELSE 'present' END AS status,
            a.time AS marked_time
        FROM students AS s
        LEFT JOIN attendance_logs AS a
            ON a.student_id = s.id AND a.date = ?
    """
    params: list[Any] = [attendance_date]
    if search.strip():
        query += " WHERE s.name LIKE ? COLLATE NOCASE OR s.student_code LIKE ? COLLATE NOCASE"
        pattern = f"%{search.strip()}%"
        params.extend([pattern, pattern])
    query += " ORDER BY s.name COLLATE NOCASE, s.id LIMIT ? OFFSET ?"
    params.extend([max(1, limit), max(0, offset)])

    with _connect() as connection:
        rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def get_student(student_id: int) -> dict[str, Any] | None:
    """Fetch all editable fields for an individual student."""
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT id, student_code, name, photo, face_encoding, created_at
            FROM students
            WHERE id = ?
            """,
            (int(student_id),),
        ).fetchone()
    return _row_to_dict(row)


def add_student(
    name: str,
    student_code: str,
    photo: bytes | None,
    face_encoding: bytes | None,
) -> int:
    """Insert a student and return the new primary key."""
    try:
        with _connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO students (student_code, name, photo, face_encoding)
                VALUES (?, ?, ?, ?)
                """,
                (student_code.strip(), name.strip(), photo, face_encoding),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        if "student_code" in str(exc).lower() or "unique" in str(exc).lower():
            raise DuplicateStudentCode(student_code) from exc
        raise


def update_student(
    student_id: int,
    name: str,
    student_code: str,
    photo: bytes | None,
    face_encoding: bytes | None,
) -> bool:
    """Update student details.  Photo and encoding are replaced together."""
    try:
        with _connect() as connection:
            cursor = connection.execute(
                """
                UPDATE students
                SET name = ?, student_code = ?, photo = ?, face_encoding = ?
                WHERE id = ?
                """,
                (
                    name.strip(),
                    student_code.strip(),
                    photo,
                    face_encoding,
                    int(student_id),
                ),
            )
            return cursor.rowcount > 0
    except sqlite3.IntegrityError as exc:
        if "student_code" in str(exc).lower() or "unique" in str(exc).lower():
            raise DuplicateStudentCode(student_code) from exc
        raise


def delete_student(student_id: int) -> bool:
    """Remove a student and, through the FK cascade, their attendance logs."""
    with _connect() as connection:
        cursor = connection.execute("DELETE FROM students WHERE id = ?", (int(student_id),))
        return cursor.rowcount > 0


def list_roster() -> list[dict[str, Any]]:
    """Return every roster student, used when linking a student login."""
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, student_code, name
            FROM students
            ORDER BY name COLLATE NOCASE, student_code
            """
        ).fetchall()
    return [dict(row) for row in rows]


def list_face_encodings() -> list[dict[str, Any]]:
    """Return only the columns needed by the recognition cache."""
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, name, face_encoding
            FROM students
            WHERE face_encoding IS NOT NULL
            ORDER BY id
            """
        ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Attendance
# ---------------------------------------------------------------------------


def get_attendance_for(student_id: int, attendance_date: str) -> dict[str, Any] | None:
    """Return a student's attendance row for a given day, if it exists."""
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT id, student_id, date, time, status
            FROM attendance_logs
            WHERE student_id = ? AND date = ?
            """,
            (int(student_id), attendance_date),
        ).fetchone()
    return _row_to_dict(row)


def mark_present(student_id: int, attendance_date: str | None = None) -> tuple[bool, str]:
    """Mark a student present exactly once.

    Returns ``(created, time)``.  When the student was already marked, their
    original timestamp is returned and no duplicate row is written.
    """
    attendance_date = attendance_date or today_iso()
    existing = get_attendance_for(student_id, attendance_date)
    if existing:
        return False, existing["time"]

    timestamp = current_time_iso()
    try:
        with _connect() as connection:
            connection.execute(
                """
                INSERT INTO attendance_logs (student_id, date, time, status)
                VALUES (?, ?, ?, 'present')
                """,
                (int(student_id), attendance_date, timestamp),
            )
        return True, timestamp
    except sqlite3.IntegrityError:
        # A second request won the race; use its original timestamp.
        existing = get_attendance_for(student_id, attendance_date)
        if existing:
            return False, existing["time"]
        raise


def dashboard_metrics(attendance_date: str | None = None) -> dict[str, int]:
    """Return the three values displayed on the dashboard."""
    attendance_date = attendance_date or today_iso()
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM students) AS total,
                (
                    SELECT COUNT(DISTINCT student_id)
                    FROM attendance_logs
                    WHERE date = ? AND status = 'present'
                ) AS present
            """,
            (attendance_date,),
        ).fetchone()
    total = int(row["total"]) if row else 0
    present = int(row["present"]) if row else 0
    return {
        "total": total,
        "present": present,
        "absent": max(total - present, 0),
    }


def recent_activity(
    attendance_date: str | None = None, limit: int = 8
) -> list[dict[str, Any]]:
    """Return today's most recent check-ins for the activity card."""
    attendance_date = attendance_date or today_iso()
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT s.name, a.time, a.status
            FROM attendance_logs AS a
            JOIN students AS s ON s.id = a.student_id
            WHERE a.date = ?
            ORDER BY a.time DESC, a.id DESC
            LIMIT ?
            """,
            (attendance_date, max(1, limit)),
        ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Role-scoped roster and dashboard data
# ---------------------------------------------------------------------------


def _id_placeholders(ids: list[int]) -> tuple[str, tuple[Any, ...]]:
    return ",".join("?" for _ in ids), tuple(ids)


def count_students_for(user: dict[str, Any] | None, search: str = "") -> int:
    ids = student_ids_for_user(user)
    if not ids:
        return 0
    placeholders, params = _id_placeholders(ids)
    query = f"SELECT COUNT(*) AS total FROM students WHERE id IN ({placeholders})"
    if search.strip():
        query += " AND (name LIKE ? COLLATE NOCASE OR student_code LIKE ? COLLATE NOCASE)"
        pattern = f"%{search.strip()}%"
        params += (pattern, pattern)
    with _connect() as connection:
        row = connection.execute(query, params).fetchone()
    return int(row["total"]) if row else 0


def list_students_with_status_for(
    user: dict[str, Any] | None,
    attendance_date: str,
    search: str = "",
    limit: int = 6,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """One page of roster cards filtered to the account's students."""
    ids = student_ids_for_user(user)
    if not ids:
        return []
    placeholders, id_params = _id_placeholders(ids)
    params: list[Any] = [attendance_date, *id_params]
    query = f"""
        SELECT
            s.id, s.student_code, s.name, s.photo, s.created_at,
            CASE WHEN a.id IS NULL THEN 'absent' ELSE 'present' END AS status,
            a.time AS marked_time
        FROM students AS s
        LEFT JOIN attendance_logs AS a
            ON a.student_id = s.id AND a.date = ?
        WHERE s.id IN ({placeholders})
    """
    if search.strip():
        query += " AND (s.name LIKE ? COLLATE NOCASE OR s.student_code LIKE ? COLLATE NOCASE)"
        pattern = f"%{search.strip()}%"
        params.extend([pattern, pattern])
    query += " ORDER BY s.name COLLATE NOCASE, s.id LIMIT ? OFFSET ?"
    params.extend([max(1, limit), max(0, offset)])

    with _connect() as connection:
        rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def dashboard_metrics_for(
    user: dict[str, Any] | None, attendance_date: str | None = None
) -> dict[str, int]:
    attendance_date = attendance_date or today_iso()
    ids = student_ids_for_user(user)
    if not ids:
        return {"total": 0, "present": 0, "absent": 0}
    placeholders, params = _id_placeholders(ids)
    with _connect() as connection:
        row = connection.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                (
                    SELECT COUNT(DISTINCT a.student_id)
                    FROM attendance_logs AS a
                    WHERE a.date = ? AND a.status = 'present'
                      AND a.student_id IN ({placeholders})
                ) AS present
            FROM students WHERE id IN ({placeholders})
            """,
            (attendance_date, *ids, *ids),
        ).fetchone()
    total = int(row["total"]) if row else 0
    present = int(row["present"]) if row else 0
    return {"total": total, "present": present, "absent": max(total - present, 0)}


def recent_activity_for(
    user: dict[str, Any] | None,
    attendance_date: str | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    attendance_date = attendance_date or today_iso()
    ids = student_ids_for_user(user)
    if not ids:
        return []
    placeholders, id_params = _id_placeholders(ids)
    with _connect() as connection:
        rows = connection.execute(
            f"""
            SELECT s.name, a.time, a.status
            FROM attendance_logs AS a
            JOIN students AS s ON s.id = a.student_id
            WHERE a.date = ? AND a.student_id IN ({placeholders})
            ORDER BY a.time DESC, a.id DESC
            LIMIT ?
            """,
            (attendance_date, *id_params, max(1, limit)),
        ).fetchall()
    return [dict(row) for row in rows]


def attendance_history(student_id: int, limit: int = 30) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT date, time, status
            FROM attendance_logs
            WHERE student_id = ?
            ORDER BY date DESC, time DESC
            LIMIT ?
            """,
            (int(student_id), max(1, limit)),
        ).fetchall()
    return [dict(row) for row in rows]


def set_attendance(student_id: int, attendance_date: str, present: bool) -> None:
    """Teacher-controlled attendance override for a single day."""
    with _connect() as connection:
        if present:
            connection.execute(
                """
                INSERT INTO attendance_logs (student_id, date, time, status)
                VALUES (?, ?, ?, 'present')
                ON CONFLICT(student_id, date) DO UPDATE SET status = 'present'
                """,
                (int(student_id), attendance_date, current_time_iso()),
            )
        else:
            connection.execute(
                "DELETE FROM attendance_logs WHERE student_id = ? AND date = ?",
                (int(student_id), attendance_date),
            )


def student_summary(student_id: int) -> dict[str, Any]:
    """Personal attendance counters for the student dashboard."""
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS marked,
                   SUM(CASE WHEN status = 'present' THEN 1 ELSE 0 END) AS present
            FROM attendance_logs WHERE student_id = ?
            """,
            (int(student_id),),
        ).fetchone()
    marked = int(row["marked"] or 0) if row else 0
    present = int(row["present"] or 0) if row else 0
    return {
        "marked": marked,
        "present": present,
        "rate": round((present / marked) * 100) if marked else 0,
    }


# ---------------------------------------------------------------------------
# Subjects and enrollment
# ---------------------------------------------------------------------------


def list_subjects(user: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    query = """
        SELECT
            s.id, s.code, s.name, s.description, s.teacher_id, s.created_at,
            u.full_name AS teacher_name, u.username AS teacher_username,
            (SELECT COUNT(*) FROM enrollments AS e WHERE e.subject_id = s.id) AS student_count
        FROM subjects AS s
        LEFT JOIN users AS u ON u.id = s.teacher_id
    """
    role = _role(user)
    params: tuple[Any, ...] = ()
    if role == "teacher":
        query += " WHERE s.teacher_id = ?"
        params = (_scope_id(user, "id"),)
    elif role == "student":
        query += " JOIN enrollments AS mine ON mine.subject_id = s.id WHERE mine.student_id = ?"
        params = (_scope_id(user, "student_id"),)
    query += " ORDER BY s.code COLLATE NOCASE, s.name COLLATE NOCASE"
    with _connect() as connection:
        rows = connection.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def list_available_subjects(student_id: int) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT s.id, s.code, s.name, s.description,
                   u.full_name AS teacher_name
            FROM subjects AS s
            LEFT JOIN users AS u ON u.id = s.teacher_id
            WHERE s.id NOT IN (
                SELECT subject_id FROM enrollments WHERE student_id = ?
            )
            ORDER BY s.code COLLATE NOCASE, s.name COLLATE NOCASE
            """,
            (int(student_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def add_subject(
    code: str, name: str, description: str, teacher_id: int | None
) -> int:
    if not code.strip() or not name.strip():
        raise AccountError("A subject code and name are required.")
    try:
        with _connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO subjects (code, name, description, teacher_id)
                VALUES (?, ?, ?, ?)
                """,
                (code.strip(), name.strip(), description.strip(), teacher_id),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise DuplicateSubjectCode(code.strip()) from exc


def update_subject(
    subject_id: int, name: str, description: str, teacher_id: int | None
) -> bool:
    with _connect() as connection:
        cursor = connection.execute(
            """
            UPDATE subjects SET name = ?, description = ?, teacher_id = ?
            WHERE id = ?
            """,
            (name.strip(), description.strip(), teacher_id, int(subject_id)),
        )
        return cursor.rowcount > 0


def delete_subject(subject_id: int) -> bool:
    with _connect() as connection:
        cursor = connection.execute("DELETE FROM subjects WHERE id = ?", (int(subject_id),))
    return cursor.rowcount > 0


def enrolled_student_ids(subject_id: int) -> list[int]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT student_id FROM enrollments WHERE subject_id = ? ORDER BY student_id",
            (int(subject_id),),
        ).fetchall()
    return [int(row["student_id"]) for row in rows]


def students_in_subject(subject_id: int) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT s.id, s.student_code, s.name
            FROM students AS s
            JOIN enrollments AS e ON e.student_id = s.id
            WHERE e.subject_id = ?
            ORDER BY s.name COLLATE NOCASE
            """,
            (int(subject_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def replace_enrollment(subject_id: int, student_ids: list[int]) -> None:
    with _connect() as connection:
        connection.execute(
            "DELETE FROM enrollments WHERE subject_id = ?", (int(subject_id),)
        )
        connection.executemany(
            "INSERT INTO enrollments (subject_id, student_id) VALUES (?, ?)",
            [(int(subject_id), int(student_id)) for student_id in set(student_ids)],
        )


def enroll_student(student_id: int, subject_id: int) -> None:
    with _connect() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO enrollments (subject_id, student_id)
            VALUES (?, ?)
            """,
            (int(subject_id), int(student_id)),
        )


def drop_subject(student_id: int, subject_id: int) -> None:
    with _connect() as connection:
        connection.execute(
            "DELETE FROM enrollments WHERE student_id = ? AND subject_id = ?",
            (int(student_id), int(subject_id)),
        )


# ---------------------------------------------------------------------------
# Announcements, quizzes, exams and scores
# ---------------------------------------------------------------------------


def list_announcements(
    user: dict[str, Any] | None = None,
    limit: int = 25,
    subject_id: int | None = None,
) -> list[dict[str, Any]]:
    query = """
        SELECT a.id, a.title, a.body, a.created_at, s.code AS subject_code,
               s.name AS subject_name
        FROM announcements AS a
        JOIN subjects AS s ON s.id = a.subject_id
    """
    role = _role(user)
    params: list[Any] = []
    if role == "student":
        query += " JOIN enrollments AS e ON e.subject_id = s.id"
    query += " WHERE 1 = 1"
    if role == "teacher":
        query += " AND s.teacher_id = ?"
        params.append(_scope_id(user, "id"))
    elif role == "student":
        query += " AND e.student_id = ?"
        params.append(_scope_id(user, "student_id"))
    if subject_id is not None:
        query += " AND a.subject_id = ?"
        params.append(int(subject_id))
    query += " ORDER BY a.created_at DESC, a.id DESC LIMIT ?"
    params.append(max(1, limit))
    with _connect() as connection:
        rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def add_announcement(
    subject_id: int, title: str, body: str, created_by: int | None = None
) -> int:
    if not title.strip() or not body.strip():
        raise AccountError("Add both a title and a message.")
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO announcements (subject_id, title, body, created_by)
            VALUES (?, ?, ?, ?)
            """,
            (int(subject_id), title.strip(), body.strip(), created_by),
        )
        return int(cursor.lastrowid)


def delete_announcement(announcement_id: int) -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM announcements WHERE id = ?", (int(announcement_id),))


def add_quiz(
    subject_id: int,
    title: str,
    scheduled_date: str,
    scheduled_time: str,
    announcement: str,
    created_by: int | None = None,
) -> int:
    """Create a quiz and optionally post its announcement to the class."""
    if not title.strip() or not scheduled_date:
        raise AccountError("Add a quiz title and schedule date.")
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO quizzes
                (subject_id, title, scheduled_date, scheduled_time, announcement, created_by)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                int(subject_id),
                title.strip(),
                scheduled_date,
                scheduled_time.strip(),
                announcement.strip(),
                created_by,
            ),
        )
        quiz_id = int(cursor.lastrowid)
        if announcement.strip():
            connection.execute(
                """
                INSERT INTO announcements (subject_id, title, body, created_by)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(subject_id),
                    f"Quiz: {title.strip()}",
                    f"{announcement.strip()}\n\nSchedule: {scheduled_date} "
                    f"{scheduled_time.strip()}".strip(),
                    created_by,
                ),
            )
        return quiz_id


def list_quizzes(
    user: dict[str, Any] | None = None, subject_id: int | None = None
) -> list[dict[str, Any]]:
    query = """
        SELECT q.*, s.code AS subject_code, s.name AS subject_name
        FROM quizzes AS q JOIN subjects AS s ON s.id = q.subject_id
        WHERE 1 = 1
    """
    params: list[Any] = []
    role = _role(user)
    if role == "teacher":
        query += " AND s.teacher_id = ?"
        params.append(_scope_id(user, "id"))
    elif role == "student":
        query += " AND s.id IN (SELECT subject_id FROM enrollments WHERE student_id = ?)"
        params.append(_scope_id(user, "student_id"))
    if subject_id is not None:
        query += " AND q.subject_id = ?"
        params.append(int(subject_id))
    query += " ORDER BY q.scheduled_date, q.scheduled_time, q.id"
    with _connect() as connection:
        rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def delete_quiz(quiz_id: int) -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM quizzes WHERE id = ?", (int(quiz_id),))


def add_exam(
    subject_id: int,
    title: str,
    exam_date: str,
    announcement: str,
    created_by: int | None = None,
) -> int:
    if not title.strip() or not exam_date:
        raise AccountError("Add an exam title and date.")
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO exams (subject_id, title, exam_date, announcement, created_by)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                int(subject_id),
                title.strip(),
                exam_date,
                announcement.strip(),
                created_by,
            ),
        )
        exam_id = int(cursor.lastrowid)
        if announcement.strip():
            connection.execute(
                """
                INSERT INTO announcements (subject_id, title, body, created_by)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(subject_id),
                    f"Exam: {title.strip()}",
                    f"{announcement.strip()}\n\nDate: {exam_date}".strip(),
                    created_by,
                ),
            )
        return exam_id


def list_exams(
    user: dict[str, Any] | None = None, subject_id: int | None = None
) -> list[dict[str, Any]]:
    query = """
        SELECT e.*, s.code AS subject_code, s.name AS subject_name
        FROM exams AS e JOIN subjects AS s ON s.id = e.subject_id
        WHERE 1 = 1
    """
    params: list[Any] = []
    role = _role(user)
    if role == "teacher":
        query += " AND s.teacher_id = ?"
        params.append(_scope_id(user, "id"))
    elif role == "student":
        query += " AND s.id IN (SELECT subject_id FROM enrollments WHERE student_id = ?)"
        params.append(_scope_id(user, "student_id"))
    if subject_id is not None:
        query += " AND e.subject_id = ?"
        params.append(int(subject_id))
    query += " ORDER BY e.exam_date, e.id"
    with _connect() as connection:
        rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def delete_exam(exam_id: int) -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM exams WHERE id = ?", (int(exam_id),))


def save_score(
    kind: str, item_id: int, student_id: int, score: float, max_score: float
) -> None:
    """Upsert a quiz or exam score with basic range validation."""
    if kind not in {"quiz", "exam"}:
        raise AccountError("Unknown score type.")
    if max_score <= 0 or score < 0 or score > max_score:
        raise AccountError("Score must be between 0 and the maximum score.")
    table = "quiz_scores" if kind == "quiz" else "exam_scores"
    column = "quiz_id" if kind == "quiz" else "exam_id"
    with _connect() as connection:
        connection.execute(
            f"""
            INSERT INTO {table} ({column}, student_id, score, max_score)
            VALUES (?, ?, ?, ?)
            ON CONFLICT({column}, student_id)
            DO UPDATE SET score = excluded.score, max_score = excluded.max_score
            """,
            (int(item_id), int(student_id), float(score), float(max_score)),
        )


def list_scores(kind: str, item_id: int) -> list[dict[str, Any]]:
    if kind not in {"quiz", "exam"}:
        return []
    table = "quiz_scores" if kind == "quiz" else "exam_scores"
    column = "quiz_id" if kind == "quiz" else "exam_id"
    with _connect() as connection:
        rows = connection.execute(
            f"""
            SELECT sc.student_id, s.student_code, s.name AS student_name,
                   sc.score, sc.max_score
            FROM {table} AS sc
            JOIN students AS s ON s.id = sc.student_id
            WHERE sc.{column} = ?
            ORDER BY s.name COLLATE NOCASE
            """,
            (int(item_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def scores_for_student(student_id: int) -> list[dict[str, Any]]:
    """Combined quiz and exam results for a student's score page."""
    with _connect() as connection:
        quizzes = connection.execute(
            """
            SELECT 'Quiz' AS kind, q.title, q.scheduled_date AS date,
                   s.code AS subject_code, s.name AS subject_name,
                   sc.score, sc.max_score
            FROM quiz_scores AS sc
            JOIN quizzes AS q ON q.id = sc.quiz_id
            JOIN subjects AS s ON s.id = q.subject_id
            WHERE sc.student_id = ?
            """,
            (int(student_id),),
        ).fetchall()
        exams = connection.execute(
            """
            SELECT 'Exam' AS kind, e.title, e.exam_date AS date,
                   s.code AS subject_code, s.name AS subject_name,
                   sc.score, sc.max_score
            FROM exam_scores AS sc
            JOIN exams AS e ON e.id = sc.exam_id
            JOIN subjects AS s ON s.id = e.subject_id
            WHERE sc.student_id = ?
            """,
            (int(student_id),),
        ).fetchall()
    rows = [dict(row) for row in [*quizzes, *exams]]
    rows.sort(key=lambda row: (row["date"], row["kind"], row["title"]), reverse=True)
    return rows


GRADING_PERIODS = ("Prelim", "Midterm", "Final")


def letter_grade(score: float, max_score: float) -> str:
    if max_score <= 0:
        return "—"
    percentage = score / max_score
    if percentage >= 0.90:
        return "A"
    if percentage >= 0.80:
        return "B"
    if percentage >= 0.70:
        return "C"
    if percentage >= 0.60:
        return "D"
    return "F"


def save_grade(
    student_id: int,
    subject_id: int,
    period: str,
    score: float,
    max_score: float,
) -> None:
    if period not in GRADING_PERIODS:
        raise AccountError("Choose a valid grading period.")
    if max_score <= 0 or score < 0 or score > max_score:
        raise AccountError("Score must be between 0 and the maximum score.")
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO grades (student_id, subject_id, period, score, max_score)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(student_id, subject_id, period)
            DO UPDATE SET score = excluded.score, max_score = excluded.max_score
            """,
            (int(student_id), int(subject_id), period, float(score), float(max_score)),
        )


def grades_for_subject(subject_id: int) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT g.student_id, s.student_code, s.name AS student_name,
                   g.period, g.score, g.max_score
            FROM grades AS g
            JOIN students AS s ON s.id = g.student_id
            WHERE g.subject_id = ?
            ORDER BY s.name COLLATE NOCASE, g.period
            """,
            (int(subject_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def grades_for_student(student_id: int) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT g.period, g.score, g.max_score,
                   s.code AS subject_code, s.name AS subject_name
            FROM grades AS g
            JOIN subjects AS s ON s.id = g.subject_id
            WHERE g.student_id = ?
            ORDER BY s.name COLLATE NOCASE, g.period
            """,
            (int(student_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def upcoming_for_student(
    student_id: int, limit: int = 5
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Next quizzes and exams for a student, used on their dashboard."""
    with _connect() as connection:
        quizzes = connection.execute(
            """
            SELECT q.title, q.scheduled_date AS date, s.name AS subject_name
            FROM quizzes AS q JOIN subjects AS s ON s.id = q.subject_id
            JOIN enrollments AS e ON e.subject_id = s.id
            WHERE e.student_id = ? AND q.scheduled_date >= ?
            ORDER BY q.scheduled_date LIMIT ?
            """,
            (int(student_id), today_iso(), max(1, limit)),
        ).fetchall()
        exams = connection.execute(
            """
            SELECT e.title, e.exam_date AS date, s.name AS subject_name
            FROM exams AS e JOIN subjects AS s ON s.id = e.subject_id
            JOIN enrollments AS en ON en.subject_id = s.id
            WHERE en.student_id = ? AND e.exam_date >= ?
            ORDER BY e.exam_date LIMIT ?
            """,
            (int(student_id), today_iso(), max(1, limit)),
        ).fetchall()
    return [dict(row) for row in quizzes], [dict(row) for row in exams]
