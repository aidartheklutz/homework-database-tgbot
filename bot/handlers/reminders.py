import html
import re
from dataclasses import dataclass, field
from telebot import TeleBot, types

from bot.database.repository import UserRepository
from bot.groups import is_valid_group
from bot.handlers.common import TRACKED_CONTENT_TYPES
from bot.reminders import ReminderRepository
from bot.services.homework_service import HomeworkService
from bot.services.reminder_service import ReminderService
from bot.utils.dates import parse_admin_datetime


@dataclass
class ReminderState:
    step: str
    values: dict = field(default_factory=dict)


def register_reminder_handlers(
    bot: TeleBot,
    service: ReminderService,
    homework_service: HomeworkService,
    users: UserRepository,
) -> None:
    states: dict[int, ReminderState] = {}
    repository = service.reminders

    @bot.message_handler(commands=["reminders"])
    def reminders_command(message):
        states.pop(message.chat.id, None)
        _send_overview(bot, message.chat.id, service)

    @bot.callback_query_handler(func=lambda call: call.data.startswith("rem:"))
    def reminder_callback(call):
        chat_id = call.message.chat.id
        action, *parts = call.data.split(":")[1:]

        if action == "add":
            group_name = users.get_group(chat_id)
            if not is_valid_group(group_name):
                bot.answer_callback_query(call.id, "Сначала выберите группу.")
                from bot.handlers.onboarding import send_start

                send_start(bot, chat_id, users)
                return
            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(
                types.InlineKeyboardButton(
                    "Для активного задания", callback_data="rem:source:assignment"
                )
            )
            keyboard.add(
                types.InlineKeyboardButton(
                    "Своё напоминание", callback_data="rem:source:custom"
                )
            )
            keyboard.add(
                types.InlineKeyboardButton(
                    "Автоматически для всех заданий", callback_data="rem:source:auto"
                )
            )
            keyboard.add(types.InlineKeyboardButton("Отмена", callback_data="rem:cancel"))
            bot.send_message(chat_id, "Какое напоминание вы хотите установить?", reply_markup=keyboard)
            bot.answer_callback_query(call.id)
            return

        if action == "source":
            source = parts[0]
            group_name = users.get_group(chat_id)
            if source == "assignment":
                items = homework_service.active_homework(group_name)
                if not items:
                    bot.answer_callback_query(call.id, "Активных заданий сейчас нет.")
                    return
                keyboard = types.InlineKeyboardMarkup()
                for item in items:
                    label = f"{item.subject} — до {item.deadline.strftime('%d.%m %H:%M')}"
                    keyboard.add(
                        types.InlineKeyboardButton(
                            label[:64], callback_data=f"rem:assignment:{item.id}"
                        )
                    )
                keyboard.add(types.InlineKeyboardButton("Отмена", callback_data="rem:cancel"))
                bot.send_message(chat_id, "Выберите активное задание:", reply_markup=keyboard)
            elif source == "custom":
                states[chat_id] = ReminderState("custom_title", {"group_name": group_name})
                bot.send_message(
                    chat_id,
                    "Введите название напоминания. Например: <b>Помыть посуду</b>",
                    parse_mode="HTML",
                )
            else:
                states[chat_id] = ReminderState("auto_offset", {"group_name": group_name})
                bot.send_message(
                    chat_id,
                    "За сколько времени до срока напоминать обо всех заданиях?",
                    reply_markup=_duration_keyboard("auto"),
                )
            bot.answer_callback_query(call.id)
            return

        if action == "assignment":
            group_name = users.get_group(chat_id)
            item = homework_service.repository.get(int(parts[0]), group_name)
            if not item or item.deadline < homework_service.current_time():
                bot.answer_callback_query(call.id, "Это задание уже недоступно.")
                return
            states[chat_id] = ReminderState(
                "kind",
                {
                    "group_name": group_name,
                    "homework_id": item.id,
                    "title": item.subject,
                },
            )
            bot.send_message(
                chat_id,
                f"Как напоминать о задании <b>{html.escape(item.subject)}</b>?",
                parse_mode="HTML",
                reply_markup=_kind_keyboard(),
            )
            bot.answer_callback_query(call.id)
            return

        if action == "kind":
            state = states.get(chat_id)
            if not state or state.step != "kind":
                bot.answer_callback_query(call.id, "Создание напоминания уже завершено.")
                return
            state.values["kind"] = parts[0]
            state.step = "duration"
            prompt = (
                "За сколько времени до срока отправить напоминание?"
                if parts[0] == "once"
                else "Как часто отправлять напоминания до наступления срока?"
            )
            bot.send_message(chat_id, prompt, reply_markup=_duration_keyboard(parts[0]))
            bot.answer_callback_query(call.id)
            return

        if action == "duration":
            state = states.get(chat_id)
            if not state or state.step not in {"duration", "auto_offset"}:
                bot.answer_callback_query(call.id, "Создание напоминания уже завершено.")
                return
            value = parts[0]
            if value == "custom":
                state.step = "custom_duration"
                bot.send_message(
                    chat_id,
                    "Введите интервал: например, <code>30м</code>, <code>2ч</code> или <code>1д</code>.",
                    parse_mode="HTML",
                )
            else:
                _finish_duration(bot, chat_id, states, repository, int(value))
            bot.answer_callback_query(call.id)
            return

        if action == "delete":
            reminders = repository.list_for_chat(chat_id)
            rules = repository.list_automatic_rules(chat_id)
            if not reminders and not rules:
                bot.answer_callback_query(call.id, "Удалять нечего.")
                return
            keyboard = types.InlineKeyboardMarkup()
            for reminder in reminders:
                keyboard.add(
                    types.InlineKeyboardButton(
                        f"Удалить: {service.title_for(reminder)}"[:64],
                        callback_data=f"rem:remove:r:{reminder.id}",
                    )
                )
            for rule in rules:
                keyboard.add(
                    types.InlineKeyboardButton(
                        "Удалить: автоматически для всех",
                        callback_data=f"rem:remove:a:{rule.id}",
                    )
                )
            keyboard.add(types.InlineKeyboardButton("Отмена", callback_data="rem:cancel"))
            bot.send_message(chat_id, "Выберите напоминание для удаления:", reply_markup=keyboard)
            bot.answer_callback_query(call.id)
            return

        if action == "remove":
            removed = (
                repository.delete_reminder(int(parts[1]), chat_id)
                if parts[0] == "r"
                else repository.delete_automatic_rule(int(parts[1]), chat_id)
            )
            bot.answer_callback_query(call.id, "Напоминание удалено." if removed else "Напоминание уже удалено.")
            _send_overview(bot, chat_id, service)
            return

        if action == "cancel":
            states.pop(chat_id, None)
            bot.answer_callback_query(call.id, "Отменено.")
            bot.send_message(chat_id, "Настройка напоминания отменена.")

    @bot.message_handler(
        func=lambda message: message.chat.id in states,
        content_types=TRACKED_CONTENT_TYPES,
    )
    def reminder_state_message(message):
        chat_id = message.chat.id
        state = states[chat_id]
        if message.text and message.text.strip().casefold() in {"/cancel", "отмена"}:
            states.pop(chat_id, None)
            bot.send_message(chat_id, "Настройка напоминания отменена.")
            return
        if not message.text:
            bot.send_message(chat_id, "Пожалуйста, отправьте значение текстом или напишите /cancel.")
            return
        value = message.text.strip()
        if state.step == "custom_title":
            if len(value) > 200:
                bot.send_message(chat_id, "Название слишком длинное. Используйте не более 200 символов.")
                return
            state.values["title"] = value
            state.step = "custom_deadline"
            bot.send_message(
                chat_id,
                "Введите срок в формате <code>ГГГГ-ММ-ДД ЧЧ:ММ</code>. Например: <code>2026-12-16 15:00</code>.",
                parse_mode="HTML",
            )
            return
        if state.step == "custom_deadline":
            try:
                deadline = parse_admin_datetime(value, is_deadline=True)
            except ValueError:
                bot.send_message(chat_id, "Не удалось распознать дату. Пример: <code>2026-12-16 15:00</code>.", parse_mode="HTML")
                return
            if deadline <= service.current_time():
                bot.send_message(chat_id, "Срок должен быть в будущем. Введите другую дату.")
                return
            state.values["deadline"] = deadline
            state.step = "kind"
            bot.send_message(chat_id, "Как отправлять это напоминание?", reply_markup=_kind_keyboard())
            return
        if state.step == "custom_duration":
            try:
                minutes = parse_duration(value)
            except ValueError:
                bot.send_message(chat_id, "Используйте формат <code>30м</code>, <code>2ч</code> или <code>1д</code>.", parse_mode="HTML")
                return
            _finish_duration(bot, chat_id, states, repository, minutes)


def _kind_keyboard() -> types.InlineKeyboardMarkup:
    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("Один раз до срока", callback_data="rem:kind:once"))
    keyboard.add(types.InlineKeyboardButton("Регулярно до срока", callback_data="rem:kind:recurring"))
    keyboard.add(types.InlineKeyboardButton("Отмена", callback_data="rem:cancel"))
    return keyboard


def _duration_keyboard(kind: str) -> types.InlineKeyboardMarkup:
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    values = (("1 час", 60), ("5 часов", 300), ("12 часов", 720), ("1 день", 1440))
    keyboard.add(
        *(types.InlineKeyboardButton(label, callback_data=f"rem:duration:{minutes}") for label, minutes in values)
    )
    keyboard.add(types.InlineKeyboardButton("Другой интервал", callback_data="rem:duration:custom"))
    keyboard.add(types.InlineKeyboardButton("Отмена", callback_data="rem:cancel"))
    return keyboard


def _finish_duration(
    bot: TeleBot,
    chat_id: int,
    states: dict[int, ReminderState],
    repository: ReminderRepository,
    minutes: int,
) -> None:
    state = states.pop(chat_id)
    if state.step == "auto_offset" or "kind" not in state.values:
        repository.set_automatic_rule(
            chat_id, state.values["group_name"], minutes
        )
        bot.send_message(
            chat_id,
            f"Готово. Для всех заданий будет отправляться напоминание {_lead_phrase(minutes)} до срока.",
        )
        return
    repository.create_reminder(
        chat_id=chat_id,
        group_name=state.values["group_name"],
        title=state.values["title"],
        deadline=state.values.get("deadline"),
        homework_id=state.values.get("homework_id"),
        kind=state.values["kind"],
        minutes=minutes,
    )
    description = (
        f"один раз {_lead_phrase(minutes)} до срока"
        if state.values["kind"] == "once"
        else f"{_every_phrase(minutes)} до наступления срока"
    )
    bot.send_message(chat_id, f"Напоминание «{state.values['title']}» установлено: {description}.")


def _send_overview(bot: TeleBot, chat_id: int, service: ReminderService) -> None:
    reminders = service.reminders.list_for_chat(chat_id)
    rules = service.reminders.list_automatic_rules(chat_id)
    lines = []
    for reminder in reminders:
        deadline = service.deadline_for(reminder)
        if deadline is None:
            deadline_text = "задание удалено"
        else:
            deadline_text = deadline.strftime("%d.%m.%Y %H:%M")
        if reminder.kind == "once":
            schedule = f"одноразово {_lead_phrase(reminder.minutes)} до срока"
        else:
            schedule = f"регулярно: {_every_phrase(reminder.minutes)}"
        lines.append(
            f"✱ <b>{html.escape(service.title_for(reminder))}</b> "
            f"(до: {deadline_text}) — {schedule}"
        )
    for rule in rules:
        lines.append(
            "✱ <b>Все задания автоматически</b> — "
            f"одноразово {_lead_phrase(rule.offset_minutes)} до срока"
        )
    count = len(lines)
    if count:
        text = f"<b>У вас установлено напоминаний: {count}</b>\n\n" + "\n".join(lines)
    else:
        text = "<b>У вас пока нет напоминаний.</b>\n\nУстановите первое напоминание, чтобы не пропустить срок."
    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("Установить напоминание", callback_data="rem:add"))
    keyboard.add(types.InlineKeyboardButton("Удалить напоминание", callback_data="rem:delete"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=keyboard)


def parse_duration(value: str) -> int:
    match = re.fullmatch(r"\s*(\d+)\s*([мm]|мин|[чh]|час(?:а|ов)?|[дd]|дн(?:я|ей)?)\s*", value.casefold())
    if not match:
        raise ValueError("invalid_duration")
    amount = int(match.group(1))
    unit = match.group(2)
    multiplier = 1 if unit in {"м", "m", "мин"} else 60 if unit in {"ч", "h", "час", "часа", "часов"} else 1440
    minutes = amount * multiplier
    if minutes <= 0 or minutes > 525_600:
        raise ValueError("invalid_duration")
    return minutes


def _duration_text(minutes: int) -> str:
    if minutes % 1440 == 0:
        value, forms = minutes // 1440, ("день", "дня", "дней")
    elif minutes % 60 == 0:
        value, forms = minutes // 60, ("час", "часа", "часов")
    else:
        value, forms = minutes, ("минуту", "минуты", "минут")
    return f"{value} {_plural(value, forms)}"


def _lead_phrase(minutes: int) -> str:
    return f"за {_duration_text(minutes)}"


def _every_phrase(minutes: int) -> str:
    if minutes == 1:
        return "каждую минуту"
    if minutes == 60:
        return "каждый час"
    if minutes == 1440:
        return "каждый день"
    return f"каждые {_duration_text(minutes)}"


def _plural(value: int, forms: tuple[str, str, str]) -> str:
    if value % 10 == 1 and value % 100 != 11:
        return forms[0]
    if value % 10 in {2, 3, 4} and value % 100 not in {12, 13, 14}:
        return forms[1]
    return forms[2]
