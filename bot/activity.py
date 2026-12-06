import json
from pathlib import Path
from threading import RLock


class ActivityRepository:
    def __init__(self, activity_path: Path, tracked_users_path: Path):
        self.activity_path = activity_path
        self.tracked_users_path = tracked_users_path
        self._lock = RLock()

    def initialize(self) -> None:
        with self._lock:
            if not self.activity_path.exists():
                self._write_json(self.activity_path, {"users": []})
            if not self.tracked_users_path.exists():
                self._write_json(
                    self.tracked_users_path,
                    {"telegram_ids": [], "usernames": []},
                )

    def record_message(self, telegram_id: int, username: str | None) -> bool:
        normalized_username = self._normalize_username(username)
        with self._lock:
            activity = self._load_activity()
            users = activity["users"]
            user = next(
                (item for item in users if item["telegram_id"] == telegram_id),
                None,
            )
            if user is None:
                user = {
                    "telegram_id": telegram_id,
                    "username": normalized_username,
                    "messages_sent": 0,
                }
                users.append(user)
            else:
                user["username"] = normalized_username
            user["messages_sent"] += 1
            users.sort(key=lambda item: item["telegram_id"])
            self._write_json(self.activity_path, activity)

            tracked = self._load_tracked()
            matched_username = (
                normalized_username is not None
                and normalized_username.casefold() in tracked["usernames"]
            )
            if matched_username:
                tracked["telegram_ids"] = sorted(
                    set(tracked["telegram_ids"]) | {telegram_id}
                )
                tracked["usernames"] = [
                    value
                    for value in tracked["usernames"]
                    if value != normalized_username.casefold()
                ]
                self._write_json(self.tracked_users_path, tracked)
            return telegram_id in tracked["telegram_ids"] or matched_username

    def track(self, selector: str) -> tuple[bool, str]:
        selector = selector.strip()
        if not selector:
            raise ValueError("empty_selector")
        with self._lock:
            tracked = self._load_tracked()
            telegram_id = self._parse_telegram_id(selector)
            if telegram_id is not None:
                changed = telegram_id not in tracked["telegram_ids"]
                if changed:
                    tracked["telegram_ids"].append(telegram_id)
                    tracked["telegram_ids"].sort()
                label = str(telegram_id)
            else:
                username = self._required_username(selector)
                matching_ids = self._ids_for_username(username)
                if matching_ids:
                    changed = any(
                        user_id not in tracked["telegram_ids"]
                        for user_id in matching_ids
                    )
                    tracked["telegram_ids"] = sorted(
                        set(tracked["telegram_ids"]) | set(matching_ids)
                    )
                else:
                    changed = username not in tracked["usernames"]
                    if changed:
                        tracked["usernames"].append(username)
                        tracked["usernames"].sort()
                label = f"@{username}"
            if changed:
                self._write_json(self.tracked_users_path, tracked)
            return changed, label

    def untrack(self, selector: str) -> tuple[int, str]:
        selector = selector.strip()
        if not selector:
            raise ValueError("empty_selector")
        with self._lock:
            tracked = self._load_tracked()
            if selector.casefold() == "all":
                removed = len(tracked["telegram_ids"]) + len(tracked["usernames"])
                if removed:
                    self._write_json(
                        self.tracked_users_path,
                        {"telegram_ids": [], "usernames": []},
                    )
                return removed, "all"

            telegram_id = self._parse_telegram_id(selector)
            if telegram_id is not None:
                before = len(tracked["telegram_ids"])
                tracked["telegram_ids"] = [
                    value for value in tracked["telegram_ids"] if value != telegram_id
                ]
                removed = before - len(tracked["telegram_ids"])
                label = str(telegram_id)
            else:
                username = self._required_username(selector)
                matching_ids = set(self._ids_for_username(username))
                before = len(tracked["telegram_ids"]) + len(tracked["usernames"])
                tracked["telegram_ids"] = [
                    value
                    for value in tracked["telegram_ids"]
                    if value not in matching_ids
                ]
                tracked["usernames"] = [
                    value for value in tracked["usernames"] if value != username
                ]
                removed = before - (
                    len(tracked["telegram_ids"]) + len(tracked["usernames"])
                )
                label = f"@{username}"
            if removed:
                self._write_json(self.tracked_users_path, tracked)
            return removed, label

    @staticmethod
    def _normalize_username(username: str | None) -> str | None:
        if not username:
            return None
        normalized = username.strip().lstrip("@").strip()
        return normalized or None

    @staticmethod
    def _parse_telegram_id(selector: str) -> int | None:
        try:
            telegram_id = int(selector)
        except ValueError:
            return None
        if telegram_id <= 0:
            raise ValueError("invalid_telegram_id")
        return telegram_id

    def _required_username(self, selector: str) -> str:
        username = self._normalize_username(selector)
        if username is None or any(character.isspace() for character in username):
            raise ValueError("invalid_username")
        return username.casefold()

    def _ids_for_username(self, username: str) -> list[int]:
        return [
            user["telegram_id"]
            for user in self._load_activity()["users"]
            if user["username"]
            and user["username"].casefold() == username
        ]

    def _load_activity(self) -> dict:
        data = self._read_json(self.activity_path, {"users": []})
        raw_users = data.get("users", []) if isinstance(data, dict) else []
        users = []
        if isinstance(raw_users, list):
            for item in raw_users:
                if not isinstance(item, dict):
                    continue
                try:
                    telegram_id = int(item["telegram_id"])
                    messages_sent = int(item.get("messages_sent", 0))
                except (KeyError, TypeError, ValueError):
                    continue
                if telegram_id <= 0 or messages_sent < 0:
                    continue
                users.append(
                    {
                        "telegram_id": telegram_id,
                        "username": self._normalize_username(item.get("username")),
                        "messages_sent": messages_sent,
                    }
                )
        return {"users": users}

    def _load_tracked(self) -> dict:
        data = self._read_json(
            self.tracked_users_path,
            {"telegram_ids": [], "usernames": []},
        )
        if not isinstance(data, dict):
            data = {}
        telegram_ids = []
        for value in data.get("telegram_ids", []):
            try:
                telegram_id = int(value)
            except (TypeError, ValueError):
                continue
            if telegram_id > 0:
                telegram_ids.append(telegram_id)
        usernames = []
        for value in data.get("usernames", []):
            if isinstance(value, str):
                username = self._normalize_username(value)
                if username:
                    usernames.append(username.casefold())
        return {
            "telegram_ids": sorted(set(telegram_ids)),
            "usernames": sorted(set(usernames)),
        }

    @staticmethod
    def _read_json(path: Path, default):
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default

    @staticmethod
    def _write_json(path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = path.with_suffix(path.suffix + ".tmp")
        temporary_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(path)
