from datetime import datetime, timedelta

from bot.database.database import Database
from bot.database.repository import HomeworkRepository
from bot.groups import SEST2
from bot.reminders import ReminderRepository
from bot.services.reminder_service import ReminderService


class FakeBot:
    def __init__(self):
        self.messages = []

    def send_message(self, chat_id, text, **kwargs):
        self.messages.append((chat_id, text, kwargs))


def make_service(tmp_path):
    database = Database(tmp_path / "test-homework.db")
    database.initialize()
    homework = HomeworkRepository(database)
    reminders = ReminderRepository(tmp_path / "test-reminders.db")
    reminders.initialize()
    return ReminderService(reminders, homework, None), homework


def test_one_time_reminder_is_delivered_only_once(tmp_path):
    service, _ = make_service(tmp_path)
    now = datetime(2026, 12, 6, 12, 0)
    service.reminders.create_reminder(
        chat_id=10,
        group_name=SEST2,
        title="Помыть посуду",
        deadline=now + timedelta(hours=5),
        kind="once",
        minutes=300,
        now=now - timedelta(minutes=1),
    )
    bot = FakeBot()

    assert service.dispatch_due(bot, now) == 1
    assert service.dispatch_due(bot, now + timedelta(minutes=1)) == 0
    assert len(bot.messages) == 1
    assert "Помыть посуду" in bot.messages[0][1]


def test_recurring_reminder_uses_current_assignment_deadline(tmp_path):
    service, homework = make_service(tmp_path)
    now = datetime(2026, 12, 6, 12, 0)
    item = homework.create(
        "Алгоритмы",
        "Решить задачи",
        now - timedelta(days=1),
        now + timedelta(days=2),
        SEST2,
    )
    reminder = service.reminders.create_reminder(
        chat_id=20,
        group_name=SEST2,
        title=item.subject,
        homework_id=item.id,
        kind="recurring",
        minutes=60,
        now=now - timedelta(hours=1),
    )
    changed_deadline = now + timedelta(days=3)
    homework.update(item.id, SEST2, deadline=changed_deadline)
    bot = FakeBot()

    assert service.dispatch_due(bot, now) == 1
    assert changed_deadline.strftime("%d.%m.%Y") in bot.messages[0][1]
    assert service.dispatch_due(bot, now + timedelta(minutes=30)) == 0
    assert service.dispatch_due(bot, now + timedelta(hours=1)) == 1
    assert service.reminders.list_for_chat(reminder.chat_id)


def test_automatic_rule_applies_once_to_each_assignment(tmp_path):
    service, homework = make_service(tmp_path)
    now = datetime(2026, 12, 6, 12, 0)
    homework.create(
        "Управление проектами",
        "Подготовить проект",
        now - timedelta(days=1),
        now + timedelta(hours=1),
        SEST2,
    )
    service.reminders.set_automatic_rule(30, SEST2, 60, now=now)
    bot = FakeBot()

    assert service.dispatch_due(bot, now) == 1
    assert service.dispatch_due(bot, now + timedelta(minutes=10)) == 0
    assert len(bot.messages) == 1


def test_default_rule_is_added_once_and_respects_user_changes(tmp_path):
    service, _ = make_service(tmp_path)
    now = datetime(2026, 12, 6, 12, 0)

    assert service.reminders.ensure_default_rule(40, SEST2, now=now) is True
    rule = service.reminders.list_automatic_rules(40)[0]
    assert rule.offset_minutes == 1440

    service.reminders.set_automatic_rule(40, SEST2, 120, now=now)
    assert service.reminders.ensure_default_rule(40, SEST2, now=now) is False
    assert service.reminders.list_automatic_rules(40)[0].offset_minutes == 120

    service.reminders.delete_automatic_rule(rule.id, 40)
    assert service.reminders.ensure_default_rule(40, SEST2, now=now) is False
    assert service.reminders.list_automatic_rules(40) == []
