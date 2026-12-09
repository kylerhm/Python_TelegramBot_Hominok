"""
Входная точка Telegram-бота.
Настройка и запуск через Application (python-telegram-bot v20+).
"""
import sys
from telegram.ext import ApplicationBuilder

from config import API_TOKEN, DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
from models import Calendar
from handlers import register_handlers


def main():
    """Настройка и запуск бота."""
    calendar = Calendar()

    # --- Обновление статистики ---
    try:
        from services import update_bot_statistics
        update_bot_statistics()
    except Exception as e:
        print(f"Не удалось обновить статистику: {e}")

    # --- Настройка бота с поддержкой прокси ---
    import os
    proxy_url = os.environ.get("TELEGRAM_PROXY")

    if proxy_url:
        print(f"Используется прокси: {proxy_url}")
        application = ApplicationBuilder().token(API_TOKEN).proxy_url(proxy_url).build()
    else:
        print("Прокси не настроен. Если бот не подключается — настройте TELEGRAM_PROXY")
        application = ApplicationBuilder().token(API_TOKEN).build()

    # Передаём calendar в services (для контекстов)
    import services
    services.calendar = calendar

    # Регистрация всех хендлеров
    register_handlers(application)

    print("Бот запущен и ждёт команд...")
    application.run_polling()


if __name__ == '__main__':
    main()
