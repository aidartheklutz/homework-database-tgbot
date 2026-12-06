import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Reminder:
    id: int
    chat_id: int
    group_name: str
    title: str
    deadline: datetime | None
    homework_id: int | None
    kind: str
    minutes: int
    created_at: datetime
    last_sent_at: datetime | None
    sent_at: datetime | None


@dataclass(frozen=True)
class AutomaticRule:
    id: int
    chat_id: int
    group_name: str
    offset_minutes: int
    created_at: datetime


class ReminderRepository:
    """Reminder storage kept deliberately separate from homework.db."""

    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    group_name TEXT NOT NULL,
                    title TEXT NOT NULL,
                    deadline DATETIME,
                    homework_id INTEGER,
                    kind TEXT NOT NULL CHECK(kind IN ('once', 'recurring')),
                    minutes INTEGER NOT NULL CHECK(minutes > 0),
                    created_at DATETIME NOT NULL,
                    last_sent_at DATETIME,
                    sent_at DATETIME
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_reminders_chat ON reminders(chat_id)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS automatic_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    group_name TEXT NOT NULL,
                    offset_minutes INTEGER NOT NULL CHECK(offset_minutes > 0),
                    created_at DATETIME NOT NULL,
                    UNIQUE(chat_id, group_name)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS automatic_deliveries (
                    rule_id INTEGER NOT NULL,
                    homework_id INTEGER NOT NULL,
                    sent_at DATETIME NOT NULL,
                    PRIMARY KEY(rule_id, homework_id)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS default_enrollments (
                    chat_id INTEGER NOT NULL,
                    group_name TEXT NOT NULL,
                    initialized_at DATETIME NOT NULL,
                    PRIMARY KEY(chat_id, group_name)
                )
                """
            )

    def create_reminder(
        self,
        chat_id: int,
        group_name: str,
        title: str,
        kind: str,
        minutes: int,
        deadline: datetime | None = None,
        homework_id: int | None = None,
        now: datetime | None = None,
    ) -> Reminder:
        if kind not in {"once", "recurring"} or minutes <= 0:
            raise ValueError("invalid_reminder")
        if homework_id is None and deadline is None:
            raise ValueError("missing_deadline")
        created_at = (now or datetime.now()).replace(microsecond=0)
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO reminders(
                    chat_id, group_name, title, deadline, homework_id, kind,
                    minutes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chat_id,
                    group_name,
                    title.strip(),
                    deadline.isoformat(sep=" ") if deadline else None,
                    homework_id,
                    kind,
                    minutes,
                    created_at.isoformat(sep=" "),
                ),
            )
            row = connection.execute(
                "SELECT * FROM reminders WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return _row_to_reminder(row)

    def list_for_chat(self, chat_id: int) -> list[Reminder]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM reminders
                WHERE chat_id = ? AND sent_at IS NULL
                ORDER BY created_at, id
                """,
                (chat_id,),
            ).fetchall()
        return [_row_to_reminder(row) for row in rows]

    def list_pending(self) -> list[Reminder]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM reminders WHERE sent_at IS NULL ORDER BY id"
            ).fetchall()
        return [_row_to_reminder(row) for row in rows]

    def delete_reminder(self, reminder_id: int, chat_id: int) -> bool:
        with self.connect() as connection:
            return connection.execute(
                "DELETE FROM reminders WHERE id = ? AND chat_id = ?",
                (reminder_id, chat_id),
            ).rowcount > 0

    def mark_sent(self, reminder_id: int, sent_at: datetime, final: bool) -> None:
        value = sent_at.replace(microsecond=0).isoformat(sep=" ")
        with self.connect() as connection:
            if final:
                connection.execute(
                    "UPDATE reminders SET last_sent_at = ?, sent_at = ? WHERE id = ?",
                    (value, value, reminder_id),
                )
            else:
                connection.execute(
                    "UPDATE reminders SET last_sent_at = ? WHERE id = ?",
                    (value, reminder_id),
                )

    def set_automatic_rule(
        self,
        chat_id: int,
        group_name: str,
        offset_minutes: int,
        now: datetime | None = None,
    ) -> AutomaticRule:
        if offset_minutes <= 0:
            raise ValueError("invalid_offset")
        created_at = (now or datetime.now()).replace(microsecond=0)
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO automatic_rules(chat_id, group_name, offset_minutes, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chat_id, group_name) DO UPDATE SET
                    offset_minutes = excluded.offset_minutes,
                    created_at = excluded.created_at
                """,
                (
                    chat_id,
                    group_name,
                    offset_minutes,
                    created_at.isoformat(sep=" "),
                ),
            )
            row = connection.execute(
                "SELECT * FROM automatic_rules WHERE chat_id = ? AND group_name = ?",
                (chat_id, group_name),
            ).fetchone()
        return _row_to_rule(row)

    def ensure_default_rule(
        self,
        chat_id: int,
        group_name: str,
        offset_minutes: int = 1440,
        now: datetime | None = None,
    ) -> bool:
        """Enroll a user once without recreating a rule they later delete."""
        if offset_minutes <= 0:
            raise ValueError("invalid_offset")
        initialized_at = (now or datetime.now()).replace(microsecond=0)
        value = initialized_at.isoformat(sep=" ")
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO default_enrollments(
                    chat_id, group_name, initialized_at
                ) VALUES (?, ?, ?)
                """,
                (chat_id, group_name, value),
            )
            if not cursor.rowcount:
                return False
            connection.execute(
                """
                INSERT OR IGNORE INTO automatic_rules(
                    chat_id, group_name, offset_minutes, created_at
                ) VALUES (?, ?, ?, ?)
                """,
                (chat_id, group_name, offset_minutes, value),
            )
        return True

    def list_automatic_rules(self, chat_id: int | None = None) -> list[AutomaticRule]:
        with self.connect() as connection:
            if chat_id is None:
                rows = connection.execute(
                    "SELECT * FROM automatic_rules ORDER BY id"
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM automatic_rules WHERE chat_id = ? ORDER BY id",
                    (chat_id,),
                ).fetchall()
        return [_row_to_rule(row) for row in rows]

    def delete_automatic_rule(self, rule_id: int, chat_id: int) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM automatic_rules WHERE id = ? AND chat_id = ?",
                (rule_id, chat_id),
            )
            if cursor.rowcount:
                connection.execute(
                    "DELETE FROM automatic_deliveries WHERE rule_id = ?", (rule_id,)
                )
            return cursor.rowcount > 0

    def automatic_was_sent(self, rule_id: int, homework_id: int) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM automatic_deliveries WHERE rule_id = ? AND homework_id = ?",
                (rule_id, homework_id),
            ).fetchone()
        return row is not None

    def mark_automatic_sent(
        self, rule_id: int, homework_id: int, sent_at: datetime
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO automatic_deliveries(rule_id, homework_id, sent_at)
                VALUES (?, ?, ?)
                """,
                (rule_id, homework_id, sent_at.replace(microsecond=0).isoformat(sep=" ")),
            )


def _parse_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _row_to_reminder(row: sqlite3.Row) -> Reminder:
    return Reminder(
        id=row["id"],
        chat_id=row["chat_id"],
        group_name=row["group_name"],
        title=row["title"],
        deadline=_parse_datetime(row["deadline"]),
        homework_id=row["homework_id"],
        kind=row["kind"],
        minutes=row["minutes"],
        created_at=_parse_datetime(row["created_at"]),
        last_sent_at=_parse_datetime(row["last_sent_at"]),
        sent_at=_parse_datetime(row["sent_at"]),
    )


def _row_to_rule(row: sqlite3.Row) -> AutomaticRule:
    return AutomaticRule(
        id=row["id"],
        chat_id=row["chat_id"],
        group_name=row["group_name"],
        offset_minutes=row["offset_minutes"],
        created_at=_parse_datetime(row["created_at"]),
    )
