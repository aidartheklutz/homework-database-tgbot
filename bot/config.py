import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_ids: frozenset[int]
    main_admin_id: int
    database_path: Path
    reminders_path: Path
    editors_path: Path
    activity_path: Path
    tracked_users_path: Path
    timezone: ZoneInfo


def load_settings() -> Settings:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN is not configured")

    raw_admin_ids = os.getenv("ADMIN_IDS", "")
    try:
        ordered_admin_ids = tuple(
            int(item.strip()) for item in raw_admin_ids.split(",") if item.strip()
        )
    except ValueError as error:
        raise RuntimeError("ADMIN_IDS must contain numeric Telegram user IDs") from error
    admin_ids = frozenset(ordered_admin_ids)
    if not admin_ids:
        raise RuntimeError("ADMIN_IDS is not configured")

    raw_main_admin_id = os.getenv("MAIN_ADMIN_ID", "").strip()
    try:
        main_admin_id = (
            int(raw_main_admin_id) if raw_main_admin_id else ordered_admin_ids[0]
        )
    except ValueError as error:
        raise RuntimeError("MAIN_ADMIN_ID must be a numeric Telegram user ID") from error
    if main_admin_id not in admin_ids:
        raise RuntimeError("MAIN_ADMIN_ID must also be included in ADMIN_IDS")

    timezone_name = os.getenv("TIMEZONE", "Asia/Bishkek")
    return Settings(
        bot_token=token,
        admin_ids=admin_ids,
        main_admin_id=main_admin_id,
        database_path=Path(os.getenv("DATABASE_PATH", "homework.db")),
        reminders_path=Path(os.getenv("REMINDERS_PATH", "reminders.db")),
        editors_path=Path(os.getenv("EDITORS_PATH", "editors.json")),
        activity_path=Path(os.getenv("ACTIVITY_PATH", "User activity.json")),
        tracked_users_path=Path(
            os.getenv("TRACKED_USERS_PATH", "tracked_users.json")
        ),
        timezone=ZoneInfo(timezone_name),
    )
