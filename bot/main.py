import logging

import telebot

from bot.activity import ActivityRepository
from bot.config import load_settings
from bot.database.database import Database
from bot.database.repository import HomeworkRepository, UserRepository
from bot.editors import EditorRepository
from bot.handlers.admin import register_admin_handlers
from bot.handlers.common import register_user_tracking
from bot.handlers.homework import register_fallback_handler, register_homework_handlers
from bot.handlers.onboarding import register_onboarding_handlers
from bot.handlers.reminders import register_reminder_handlers
from bot.reminders import ReminderRepository
from bot.services.homework_service import HomeworkService
from bot.services.reminder_service import ReminderService, ReminderWorker


def create_bot():
    settings = load_settings()
    database = Database(settings.database_path)
    database.initialize()
    homework_repository = HomeworkRepository(database)
    user_repository = UserRepository(database)
    editor_repository = EditorRepository(settings.editors_path)
    activity_repository = ActivityRepository(
        settings.activity_path, settings.tracked_users_path
    )
    activity_repository.initialize()
    service = HomeworkService(homework_repository, settings.timezone)
    reminder_repository = ReminderRepository(settings.reminders_path)
    reminder_repository.initialize()
    for chat_id in user_repository.list_all_chat_ids():
        group_name = user_repository.get_group(chat_id)
        if group_name:
            reminder_repository.ensure_default_rule(chat_id, group_name)
    reminder_service = ReminderService(
        reminder_repository, homework_repository, settings.timezone
    )
    bot = telebot.TeleBot(settings.bot_token)
    register_user_tracking(
        bot, user_repository, activity_repository, settings.main_admin_id
    )
    register_onboarding_handlers(
        bot,
        user_repository,
        on_group_selected=reminder_repository.ensure_default_rule,
    )
    register_reminder_handlers(bot, reminder_service, service, user_repository)
    register_homework_handlers(bot, service, user_repository)
    register_admin_handlers(
        bot,
        service,
        settings.admin_ids,
        user_repository,
        editor_repository,
        activity_repository,
        settings.database_path,
        settings.reminders_path,
    )
    register_fallback_handler(bot)
    bot.reminder_worker = ReminderWorker(bot, reminder_service)
    return bot


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bot = create_bot()
    bot.reminder_worker.start()
    try:
        bot.infinity_polling(skip_pending=True)
    finally:
        bot.reminder_worker.stop()


if __name__ == "__main__":
    main()
