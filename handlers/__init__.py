"""
Пакет обработчиков Telegram-бота.
Регистрация всех хендлеров в Application (python-telegram-bot v20+).
"""
from telegram.ext import (
    CommandHandler, CallbackQueryHandler, MessageHandler,
)
from telegram import Update
from telegram.ext import filters


def register_handlers(application):
    """Регистрирует все обработчики в Application."""
    from handlers.commands import (
        start_handler, register_handler, login_handler, calendar_handler,
        my_stats_handler, event_create_handler, event_read_handler,
        event_edit_handler, event_delete_handler, event_show_all_handler,
        public_events_handler, share_event_handler, export_events_handler,
    )
    from handlers.callbacks import menu_callback_handler, public_callback_handler
    from handlers.meetings import (
        invite_meeting, my_meetings, meeting_callback_handler, text_handler,
    )

    # Основные команды
    application.add_handler(CommandHandler('start', start_handler))
    application.add_handler(CommandHandler('register', register_handler))
    application.add_handler(CommandHandler('login', login_handler))

    # Команды календаря
    application.add_handler(CommandHandler('calendar', calendar_handler))
    application.add_handler(CommandHandler('my_stats', my_stats_handler))
    application.add_handler(CommandHandler('create_event', event_create_handler))
    application.add_handler(CommandHandler('read_event', event_read_handler))
    application.add_handler(CommandHandler('edit_event', event_edit_handler))
    application.add_handler(CommandHandler('delete_event', event_delete_handler))
    application.add_handler(CommandHandler('all_events', event_show_all_handler))
    application.add_handler(CommandHandler('public_events', public_events_handler))
    application.add_handler(CommandHandler('share_event', share_event_handler))

    # Callback-обработчики
    application.add_handler(CallbackQueryHandler(
        public_callback_handler, pattern=r'^public_'
    ))
    application.add_handler(CallbackQueryHandler(menu_callback_handler, pattern=r'^menu_'))

    # Команды встреч
    application.add_handler(CommandHandler('invite_meeting', invite_meeting))
    application.add_handler(CommandHandler('my_meetings', my_meetings))
    application.add_handler(CallbackQueryHandler(meeting_callback_handler, pattern=r'^(confirm|decline)_'))

    # Экспорт и текстовые сообщения
    application.add_handler(CommandHandler('export', export_events_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
