import html
import logging
from datetime import datetime, timedelta
from threading import Event, Thread
from zoneinfo import ZoneInfo

from telebot import TeleBot

from bot.database.repository import Homework, HomeworkRepository
from bot.reminders import AutomaticRule, Reminder, ReminderRepository
from bot.utils.dates import now_in_timezone


class ReminderService:
    def __init__(
        self,
        reminders: ReminderRepository,
        homework: HomeworkRepository,
        timezone: ZoneInfo,
    ):
        self.reminders = reminders
        self.homework = homework
        self.timezone = timezone

    def current_time(self) -> datetime:
        return now_in_timezone(self.timezone)

    def deadline_for(self, reminder: Reminder) -> datetime | None:
        if reminder.homework_id is None:
            return reminder.deadline
        item = self.homework.get(reminder.homework_id, reminder.group_name)
        return item.deadline if item else None

    def title_for(self, reminder: Reminder) -> str:
        if reminder.homework_id is None:
            return reminder.title
        item = self.homework.get(reminder.homework_id, reminder.group_name)
        return item.subject if item else reminder.title

    def due_explicit(self, now: datetime) -> list[tuple[Reminder, datetime]]:
        due = []
        for reminder in self.reminders.list_pending():
            deadline = self.deadline_for(reminder)
            if deadline is None or now > deadline:
                continue
            if reminder.kind == "once":
                scheduled_at = deadline - timedelta(minutes=reminder.minutes)
                if scheduled_at <= now:
                    due.append((reminder, deadline))
            else:
                previous = reminder.last_sent_at or reminder.created_at
                if previous + timedelta(minutes=reminder.minutes) <= now:
                    due.append((reminder, deadline))
        return due

    def due_automatic(
        self, now: datetime
    ) -> list[tuple[AutomaticRule, Homework]]:
        due = []
        for rule in self.reminders.list_automatic_rules():
            for item in self.homework.list_active(now, rule.group_name):
                if self.reminders.automatic_was_sent(rule.id, item.id):
                    continue
                if item.deadline - timedelta(minutes=rule.offset_minutes) <= now <= item.deadline:
                    due.append((rule, item))
        return due

    def dispatch_due(self, bot: TeleBot, now: datetime | None = None) -> int:
        current = (now or self.current_time()).replace(microsecond=0)
        sent = 0
        for reminder in self.reminders.list_pending():
            deadline = self.deadline_for(reminder)
            if deadline is not None and deadline < current:
                self.reminders.mark_sent(reminder.id, current, final=True)
        for reminder, deadline in self.due_explicit(current):
            try:
                bot.send_message(
                    reminder.chat_id,
                    _notification_text(self.title_for(reminder), deadline),
                    parse_mode="HTML",
                )
            except Exception:
                logging.getLogger(__name__).exception(
                    "Could not deliver reminder %s", reminder.id
                )
                continue
            self.reminders.mark_sent(
                reminder.id, current, final=reminder.kind == "once"
            )
            sent += 1

        for rule, item in self.due_automatic(current):
            try:
                bot.send_message(
                    rule.chat_id,
                    _notification_text(item.subject, item.deadline),
                    parse_mode="HTML",
                )
            except Exception:
                logging.getLogger(__name__).exception(
                    "Could not deliver automatic reminder %s for homework %s",
                    rule.id,
                    item.id,
                )
                continue
            self.reminders.mark_automatic_sent(rule.id, item.id, current)
            sent += 1
        return sent


class ReminderWorker:
    def __init__(self, bot: TeleBot, service: ReminderService, interval: int = 30):
        self.bot = bot
        self.service = service
        self.interval = interval
        self._stop = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = Thread(target=self._run, name="reminder-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.interval + 1)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.service.dispatch_due(self.bot)
            except Exception:
                logging.getLogger(__name__).exception("Reminder worker iteration failed")
            self._stop.wait(self.interval)


def _notification_text(title: str, deadline: datetime) -> str:
    return (
        "⏰ <b>Напоминание</b>\n\n"
        f"<b>{html.escape(title)}</b>\n"
        f"Срок: {deadline.strftime('%d.%m.%Y в %H:%M')}"
    )
