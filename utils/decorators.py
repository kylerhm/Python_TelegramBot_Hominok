"""
Декораторы для обработчиков бота.
"""
import functools
import logging
import time
from telegram import Update
from telegram.ext import ContextTypes
from django.db import connection
from events.models import TelegramUser

logger = logging.getLogger(__name__)

# Простой rate limiter: {user_id: [timestamps]}
_rate_limit_store = {}
_RATE_LIMIT_MAX_REQUESTS = 10  # максимум запросов
_RATE_LIMIT_WINDOW = 60  # окно в секундах


def require_registration(handler):
    """Декоратор: проверяет, что пользователь зарегистрирован."""
    @functools.wraps(handler)
    def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if not TelegramUser.objects.filter(telegram_id=user.id).exists():
            if update.effective_message:
                update.effective_message.reply_text("Сначала зарегистрируйтесь: /register")
            return
        return handler(update, context)
    return wrapper


def handle_errors(handler):
    """Декоратор: перехватывает ошибки и отправляет сообщение пользователю."""
    @functools.wraps(handler)
    def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            return handler(update, context)
        except ValueError:
            if update.effective_message:
                update.effective_message.reply_text("ID события должно быть числом.")
        except Exception as e:
            logger.error(f"Error in handler: {e}", exc_info=True)
            if update.effective_message:
                update.effective_message.reply_text("Произошла ошибка. Попробуйте позже.")
    return wrapper


def rate_limit(max_requests=_RATE_LIMIT_MAX_REQUESTS, window=_RATE_LIMIT_WINDOW):
    """Декоратор: ограничивает количество запросов за окно времени."""
    def decorator(handler):
        @functools.wraps(handler)
        def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
            user = update.effective_user
            if not user:
                return handler(update, context)

            now = time.time()
            user_id = user.id

            # Очистка старых записей
            if user_id in _rate_limit_store:
                _rate_limit_store[user_id] = [
                    t for t in _rate_limit_store[user_id] if now - t < window
                ]
            else:
                _rate_limit_store[user_id] = []

            if len(_rate_limit_store[user_id]) >= max_requests:
                if update.effective_message:
                    update.effective_message.reply_text(
                        "⏳ Слишком много запросов. Подождите немного."
                    )
                return

            _rate_limit_store[user_id].append(now)
            return handler(update, context)
        return wrapper
    return decorator
