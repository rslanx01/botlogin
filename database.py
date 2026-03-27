import sqlite3
from datetime import datetime
from typing import List, Optional, Tuple

DB_PATH = "attendance.db"


def init_db() -> None:
    """تهيئة قاعدة البيانات وإنشاء الجداول إذا لم تكن موجودة."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                checkin_time TEXT NOT NULL,
                checkout_time TEXT,
                duration INTEGER
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                moderator_id INTEGER NOT NULL,
                reason TEXT,
                created_at TEXT NOT NULL
            )
            """
        )

        conn.commit()


def _get_connection() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def start_session(user_id: int) -> bool:
    now = datetime.utcnow().isoformat()
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM attendance WHERE user_id = ? AND checkout_time IS NULL",
            (user_id,),
        )
        existing = cursor.fetchone()
        if existing:
            return False

        cursor.execute(
            """
            INSERT INTO attendance (user_id, checkin_time, checkout_time, duration)
            VALUES (?, ?, NULL, NULL)
            """,
            (user_id, now),
        )
        conn.commit()
    return True


def end_session(user_id: int) -> Optional[int]:
    now = datetime.utcnow()
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, checkin_time
            FROM attendance
            WHERE user_id = ? AND checkout_time IS NULL
            ORDER BY checkin_time DESC
            LIMIT 1
            """,
            (user_id,),
        )
        row = cursor.fetchone()
        if not row:
            return None

        record_id, checkin_time_str = row
        checkin_time = datetime.fromisoformat(checkin_time_str)
        duration_seconds = int((now - checkin_time).total_seconds())

        cursor.execute(
            """
            UPDATE attendance
            SET checkout_time = ?, duration = ?
            WHERE id = ?
            """,
            (now.isoformat(), duration_seconds, record_id),
        )
        conn.commit()

    return duration_seconds


def get_total_duration(user_id: int) -> Tuple[int, int]:
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COALESCE(SUM(duration), 0) FROM attendance WHERE user_id = ?",
            (user_id,),
        )
        total = cursor.fetchone()[0] or 0

        cursor.execute(
            "SELECT COUNT(*) FROM attendance WHERE user_id = ? AND duration IS NOT NULL",
            (user_id,),
        )
        count = cursor.fetchone()[0] or 0

    return int(total), int(count)


def add_manual_hours(user_id: int, hours: float) -> int:
    seconds = int(hours * 3600)
    if seconds <= 0:
        return 0

    now = datetime.utcnow().isoformat()
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO attendance (user_id, checkin_time, checkout_time, duration)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, now, now, seconds),
        )
        conn.commit()

    return seconds


def subtract_manual_hours(user_id: int, hours: float) -> int:
    seconds = int(hours * 3600)
    if seconds <= 0:
        return 0

    current_total, _ = get_total_duration(user_id)
    if current_total <= 0:
        return 0

    seconds_to_remove = min(seconds, current_total)

    now = datetime.utcnow().isoformat()
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO attendance (user_id, checkin_time, checkout_time, duration)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, now, now, -seconds_to_remove),
        )
        conn.commit()

    return seconds_to_remove


def clear_user_hours(user_id: int) -> int:
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COALESCE(SUM(duration), 0) FROM attendance WHERE user_id = ?",
            (user_id,),
        )
        total = cursor.fetchone()[0] or 0

        cursor.execute("DELETE FROM attendance WHERE user_id = ?", (user_id,))
        conn.commit()

    return int(total)


def add_warning(user_id: int, moderator_id: int, reason: str | None = None) -> int:
    now = datetime.utcnow().isoformat()
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO warnings (user_id, moderator_id, reason, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, moderator_id, reason or "", now),
        )
        cursor.execute("SELECT COUNT(*) FROM warnings WHERE user_id = ?", (user_id,))
        count = cursor.fetchone()[0] or 0
        conn.commit()

    return int(count)


def get_warning_count(user_id: int) -> int:
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM warnings WHERE user_id = ?", (user_id,))
        count = cursor.fetchone()[0] or 0
    return int(count)


def get_leaderboard(limit: int = 10) -> List[Tuple[int, int]]:
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT user_id, COALESCE(SUM(duration), 0) AS total_duration
            FROM attendance
            WHERE duration IS NOT NULL
            GROUP BY user_id
            ORDER BY total_duration DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = cursor.fetchall()

    return [(int(user_id), int(total)) for user_id, total in rows]


def get_active_sessions() -> List[Tuple[int, str]]:
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT user_id, checkin_time
            FROM attendance
            WHERE checkout_time IS NULL
            ORDER BY checkin_time ASC
            """
        )
        rows = cursor.fetchall()

    return [(int(user_id), str(checkin_time)) for user_id, checkin_time in rows]


def format_duration(seconds: int) -> str:
    if seconds <= 0:
        return "0 ثانية"

    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)

    parts = []
    if days:
        parts.append(f"{days} يوم")
    if hours:
        parts.append(f"{hours} ساعة")
    if minutes:
        parts.append(f"{minutes} دقيقة")
    if sec:
        parts.append(f"{sec} ثانية")

    return " و ".join(parts)

