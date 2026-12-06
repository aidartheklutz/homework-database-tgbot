from datetime import timedelta

from telebot import TeleBot, types

from bot.database.repository import Homework, UserRepository
from bot.groups import is_valid_group
from bot.handlers.common import (
    ACTIVE_BUTTON,
    HELP_TEXT,
    TODAY_BUTTON,
    TOMORROW_BUTTON,
    TRACKED_CONTENT_TYPES,
    main_menu_keyboard,
    send_homework,
    send_long,
)
from bot.services.homework_service import HomeworkService, parse_history_arguments
from bot.utils.dates import russian_month
from bot.utils.formatting import format_grouped_full, format_history_index, format_homework

MONTHS_PER_PAGE = 8


def _month_keyboard(kind: str, months: list[tuple[int, int]], page: int) -> types.InlineKeyboardMarkup:
    keyboard = types.InlineKeyboardMarkup()
    start = page * MONTHS_PER_PAGE
    for year, month in months[start:start + MONTHS_PER_PAGE]:
        keyboard.add(types.InlineKeyboardButton(russian_month(year, month), callback_data=f"{kind}:{year}:{month}"))
    navigation = []
    if page > 0:
        navigation.append(types.InlineKeyboardButton("‹ Назад", callback_data=f"{kind}_page:{page - 1}"))
#      navigation.append(types.InlineKeyboardButton("‹ Back", callback_data=f"{kind}_page:{page - 1}"))
    if start + MONTHS_PER_PAGE < len(months):
        navigation.append(types.InlineKeyboardButton("Далее ›", callback_data=f"{kind}_page:{page + 1}"))
#      navigation.append(types.InlineKeyboardButton("Next ›", callback_data=f"{kind}_page:{page + 1}"))
    if navigation:
        keyboard.row(*navigation)
    return keyboard


def _send_homework_list(bot: TeleBot, chat_id: int, header: str, items: list[Homework]) -> None:
    bot.send_message(chat_id, header, parse_mode="HTML")
    for item in items:
        send_homework(bot, chat_id, item)


def register_homework_handlers(bot: TeleBot, service: HomeworkService, users: UserRepository) -> None:
    def selected_group(chat_id: int) -> str:
        return users.get_group(chat_id)

    @bot.message_handler(commands=["help"])
    def help_command(message):
        bot.send_message(
            message.chat.id,
            HELP_TEXT,
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )

    @bot.message_handler(commands=["about"])
    def about_command(message):
        bot.send_message(message.chat.id, f"<b>Информация о боте</b>\n\nБот был создан и поддерживается Айдаром Ырысовым специально для группы SEST-2-25. \n✱ <a href='https://t.me/aidartheklutz'>Связаться со мной</a>\n✱ <a href='https://t.me/theklutzcomm'>Мой ТГК</a>\n✱ <a href='https://aidartheklutz.github.io'>Мой сайт</a>\n✱ <a href='https://aidartheklutz.github.io/projects'>Мои проекты</a>\n\nСпасибо <a href='https://macestudios.ru'>Mace Dev</a> за предоставление хостинга.\n\n<i>aidartheklutz 2026</i>", parse_mode="HTML")

    @bot.message_handler(func=lambda message: message.text == TODAY_BUTTON)
    @bot.message_handler(commands=["today"])
    def today_command(message):
        items = service.due_on(service.current_time().date(), selected_group(message.chat.id))
        if not items:
            bot.send_message(message.chat.id, "На сегодня заданий со сроком сдачи нет.")
#          bot.send_message(message.chat.id, "No homework due today.")
            return
        _send_homework_list(bot, message.chat.id, f"<b>Задания на сегодня</b> (всего: {len(items)}):", items)
#      _send_homework_list(bot, message.chat.id, f"<b>Homework due today</b> (total: {len(items)}):", items)

    @bot.message_handler(func=lambda message: message.text == TOMORROW_BUTTON)
    @bot.message_handler(commands=["tmrw"])
    def tomorrow_command(message):
        items = service.due_on(service.current_time().date() + timedelta(days=1), selected_group(message.chat.id))
        if not items:
            bot.send_message(message.chat.id, "На завтра заданий со сроком сдачи нет.")
#          bot.send_message(message.chat.id, "No homework due tomorrow.")
            return
        _send_homework_list(bot, message.chat.id, f"<b>Задания на завтра</b> (всего: {len(items)}):", items)
#      _send_homework_list(bot, message.chat.id, f"<b>Homework due tomorrow</b> (total: {len(items)}):", items)

    @bot.message_handler(func=lambda message: message.text == ACTIVE_BUTTON)
    @bot.message_handler(commands=["active"])
    def active_command(message):
        argument = "" if message.text == ACTIVE_BUTTON else _command_argument(message.text)
        if argument.casefold() == "all":
            items = service.active_homework(selected_group(message.chat.id))
            if not items:
                bot.send_message(message.chat.id, "Сейчас нет активных домашних заданий.")
#              bot.send_message(message.chat.id, "No active homework right now.")
                return
            _send_homework_list(bot, message.chat.id, f"<b>Все активные задания</b> (всего: {len(items)}):", items)
#          _send_homework_list(bot, message.chat.id, f"<b>All active homework</b> (total: {len(items)}):", items)
            return
        if argument:
            bot.send_message(message.chat.id, "Используйте /active или /active all.")
#          bot.send_message(message.chat.id, "Use /active or /active all.")
            return
        months = service.active_months(selected_group(message.chat.id))
        if not months:
            bot.send_message(message.chat.id, "Сейчас нет активных домашних заданий.")
#          bot.send_message(message.chat.id, "No active homework right now.")
            return
        bot.send_message(message.chat.id, "Выберите месяц с активными заданиями:", reply_markup=_month_keyboard("active", months, 0))
#      bot.send_message(message.chat.id, "Select a month with active homework:", reply_markup=_month_keyboard("active", months, 0))

    @bot.message_handler(commands=["history"])
    def history_command(message):
        argument = _command_argument(message.text)
        if not argument:
            months = service.historical_months(selected_group(message.chat.id))
            if not months:
                bot.send_message(message.chat.id, "Прошедших домашних заданий пока нет.")
#              bot.send_message(message.chat.id, "No past homework yet.")
                return
            bot.send_message(message.chat.id, f"Выберите месяц с прошедшими заданиями.\n\nЧтобы получить полное описание заданий, напишите <b>/history [Дата дедлайна]</b>. \n\nНапример: <code>/history 2026-11-03</code>", reply_markup=_month_keyboard("history", months, 0), parse_mode="HTML")
            return
        try:
            request = parse_history_arguments(argument)
        except ValueError:
            bot.send_message(message.chat.id, f"Используйте дату в формате:\n\n<b>/history 2026-11-03</b>\n\nЧтобы получить задания только по определённым предметам:\n\n<b>/history 2026-11-03 Машинное обучение, Линейная алгебра</b>", parse_mode="HTML")
#          bot.send_message(message.chat.id, "Use date in format:\n\n/history 2026-11-04\n\nTo get homework for specific subjects:\n\n/history 2026-11-04 Machine Learning, Linear Algebra")
            return
        items = service.historical_for_request(request, selected_group(message.chat.id))
        if not items:
            bot.send_message(message.chat.id, "За указанную дату подходящих прошедших домашних заданий нет.")
#          bot.send_message(message.chat.id, "No matching past homework for the specified date.")
            return
        _send_homework_list(bot, message.chat.id, f"<b>Прошедшие задания ({request.requested_date.strftime('%d.%m.%Y')})</b> (всего: {len(items)}):", items)
#      _send_homework_list(bot, message.chat.id, f"<b>Past homework ({request.requested_date.strftime('%d.%m.%Y')})</b> (total: {len(items)}):", items)

    @bot.callback_query_handler(func=lambda call: call.data.startswith(("active:", "history:", "active_page:", "history_page:")))
    def month_callback(call):
        group_name = selected_group(call.message.chat.id)
        if not is_valid_group(group_name):
            bot.answer_callback_query(call.id, "Сначала выберите группу.")
            from bot.handlers.onboarding import send_start
            send_start(bot, call.message.chat.id, users)
            return
        kind, *values = call.data.split(":")
        if kind.endswith("_page"):
            base_kind = kind.removesuffix("_page")
            months = service.active_months(group_name) if base_kind == "active" else service.historical_months(group_name)
            page = int(values[0])
            if not months:
                bot.answer_callback_query(call.id, "Список обновлён.")
#              bot.answer_callback_query(call.id, "List updated.")
                return
            bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=_month_keyboard(base_kind, months, page))
            bot.answer_callback_query(call.id)
            return
        year, month = int(values[0]), int(values[1])
        items = service.active_for_month(year, month, group_name) if kind == "active" else service.historical_for_month(year, month, group_name)
        if not items:
            bot.answer_callback_query(call.id, "Для этого месяца заданий больше нет.")
#          bot.answer_callback_query(call.id, "No more homework for this month.")
            return
        bot.answer_callback_query(call.id)
        if kind == "active":
            _send_homework_list(bot, call.message.chat.id, f"<b>{russian_month(year, month)}</b> (заданий: {len(items)}):", items)
#          _send_homework_list(bot, call.message.chat.id, f"<b>{russian_month(year, month)}</b> (homework count: {len(items)}):", items)
        else:
            heading = f"<b>{russian_month(year, month)}</b>\n\n"
            output = format_history_index(items)
            send_long(bot, call.message.chat.id, heading + output, parse_mode="HTML")


def register_fallback_handler(bot: TeleBot) -> None:
    @bot.message_handler(func=lambda message: True, content_types=TRACKED_CONTENT_TYPES)
    def fallback_help(message):
        bot.send_message(message.chat.id, HELP_TEXT, parse_mode="HTML")


def _command_argument(text: str) -> str:
    pieces = text.strip().split(None, 1)
    return pieces[1].strip() if len(pieces) > 1 else ""
