"""
Database initialization and rolling slot window management.
"""

import sqlite3
from datetime import datetime, timedelta
from typing import Optional


DB_NAME = "interview_slots.db"
DAYS_AHEAD = 3
START_HOUR = 9
END_HOUR = 18
SLOT_INTERVAL_MINUTES = 30
DELETE_PAST_BOOKED_SLOTS = True


def ensure_schema(cursor: sqlite3.Cursor) -> None:
    """Create required tables and indexes if they do not exist."""
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS available_slots (
            slot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_date TEXT NOT NULL,
            slot_time TEXT NOT NULL,
            is_booked INTEGER DEFAULT 0,
            candidate_email TEXT,
            candidate_name TEXT,
            livekit_room_name TEXT,
            livekit_token TEXT,
            resume_text TEXT,
            jd_text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            booked_at TIMESTAMP
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS interview_sessions (
            session_id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_id INTEGER,
            candidate_email TEXT NOT NULL,
            room_name TEXT NOT NULL,
            bot_joined INTEGER DEFAULT 0,
            interview_started TIMESTAMP,
            interview_ended TIMESTAMP,
            transcript TEXT,
            score REAL,
            status TEXT DEFAULT 'scheduled',
            recording_url TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (slot_id) REFERENCES available_slots(slot_id)
        )
        """
    )

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_room_name ON interview_sessions(room_name)")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_slot_date_time ON available_slots(slot_date, slot_time)"
    )


def cleanup_unbooked_slots_outside_window(
    cursor: sqlite3.Cursor, conn: sqlite3.Connection, now: Optional[datetime] = None
) -> int:
    """
    Keep unbooked slots only in rolling window [today, today + DAYS_AHEAD - 1].
    For today, remove slots older than current time.
    """
    now = now or datetime.now()
    today = now.date()
    window_end = today + timedelta(days=DAYS_AHEAD - 1)

    cursor.execute(
        """
        DELETE FROM available_slots
        WHERE is_booked = 0
          AND (
            slot_date < ?
            OR slot_date > ?
            OR (slot_date = ? AND slot_time < ?)
          )
        """,
        (
            today.strftime("%Y-%m-%d"),
            window_end.strftime("%Y-%m-%d"),
            today.strftime("%Y-%m-%d"),
            now.strftime("%H:%M"),
        ),
    )
    deleted = cursor.rowcount
    conn.commit()
    return deleted


def cleanup_past_booked_slots(
    cursor: sqlite3.Cursor, conn: sqlite3.Connection, now: Optional[datetime] = None
) -> int:
    """
    Delete booked slots in the past and related interview sessions.
    Enabled via DELETE_PAST_BOOKED_SLOTS.
    """
    if not DELETE_PAST_BOOKED_SLOTS:
        return 0

    now = now or datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M")

    cursor.execute(
        """
        SELECT slot_id
        FROM available_slots
        WHERE is_booked = 1
          AND (slot_date < ? OR (slot_date = ? AND slot_time < ?))
        """,
        (today_str, today_str, time_str),
    )
    past_booked_slot_ids = [row[0] for row in cursor.fetchall()]
    if not past_booked_slot_ids:
        return 0

    placeholders = ",".join("?" for _ in past_booked_slot_ids)
    cursor.execute(
        f"DELETE FROM interview_sessions WHERE slot_id IN ({placeholders})",
        past_booked_slot_ids,
    )
    cursor.execute(
        f"DELETE FROM available_slots WHERE slot_id IN ({placeholders})",
        past_booked_slot_ids,
    )
    deleted = cursor.rowcount
    conn.commit()
    return deleted


def generate_future_slots(
    cursor: sqlite3.Cursor, conn: sqlite3.Connection, now: Optional[datetime] = None
) -> int:
    """Generate missing slots for today through today + DAYS_AHEAD - 1."""
    now = now or datetime.now()
    today = now.date()
    slots_to_insert = []

    for day in range(DAYS_AHEAD):
        current_date = today + timedelta(days=day)
        date_str = current_date.strftime("%Y-%m-%d")

        current_time = datetime(
            current_date.year, current_date.month, current_date.day, START_HOUR, 0
        )
        end_time = datetime(current_date.year, current_date.month, current_date.day, END_HOUR, 0)

        while current_time < end_time:
            time_str = current_time.strftime("%H:%M")
            if current_time >= now:
                cursor.execute(
                    """
                    SELECT 1
                    FROM available_slots
                    WHERE slot_date = ? AND slot_time = ?
                    """,
                    (date_str, time_str),
                )
                if not cursor.fetchone():
                    slots_to_insert.append((date_str, time_str))
            current_time += timedelta(minutes=SLOT_INTERVAL_MINUTES)

    if slots_to_insert:
        cursor.executemany(
            "INSERT INTO available_slots (slot_date, slot_time) VALUES (?, ?)", slots_to_insert
        )
        conn.commit()
    return len(slots_to_insert)


def refresh_slot_window(
    cursor: sqlite3.Cursor, conn: sqlite3.Connection, now: Optional[datetime] = None
) -> None:
    """Run rolling cleanup + generation for slots."""
    now = now or datetime.now()
    deleted_booked = cleanup_past_booked_slots(cursor, conn, now=now)
    deleted = cleanup_unbooked_slots_outside_window(cursor, conn, now=now)
    inserted = generate_future_slots(cursor, conn, now=now)
    print(
        "Rolling slot refresh complete: "
        f"deleted_unbooked={deleted}, deleted_booked={deleted_booked}, "
        f"inserted={inserted}, days={DAYS_AHEAD}"
    )


def init_database() -> None:
    """Initialize DB schema and refresh rolling slot window."""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    ensure_schema(cursor)
    conn.commit()
    refresh_slot_window(cursor, conn)
    conn.close()
    print("Database initialized and slots refreshed successfully.")


if __name__ == "__main__":
    init_database()
