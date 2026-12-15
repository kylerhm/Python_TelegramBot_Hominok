"""
Конфигурация бота: переменные окружения, настройки Django и БД.
"""
import os
import sys
import logging

from dotenv import load_dotenv

load_dotenv()

# --- Logging configuration ---
import os as _os
_log_dir = _os.environ.get("BOT_LOG_DIR", "/tmp")
logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(_os.path.join(_log_dir, "bot.log"), encoding="utf-8"),
    ],
)

# --- Telegram API Token ---
API_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not API_TOKEN:
    raise RuntimeError("Не задан TELEGRAM_BOT_TOKEN! Проверьте файл .env")

# --- Database settings ---
DB_HOST = os.getenv('DB_HOST')
DB_PORT = int(os.getenv('DB_PORT', '5432'))
DB_NAME = os.getenv('DB_NAME')
DB_USER = os.getenv('DB_USER')
DB_PASSWORD = os.getenv('DB_PASSWORD')

if not all([DB_HOST, DB_NAME, DB_USER, DB_PASSWORD]):
    missing = [k for k, v in
               {'DB_HOST': DB_HOST, 'DB_NAME': DB_NAME, 'DB_USER': DB_USER, 'DB_PASSWORD': DB_PASSWORD}.items() if
               not v]
    raise RuntimeError(f"Не заданы переменные окружения для БД: {', '.join(missing)}. Проверьте .env")

# --- Django setup ---
from pathlib import Path

base_dir = Path(__file__).resolve().parent
# Добавляем admin_panel в путь для импорта Django моделей
sys.path.insert(0, str(base_dir / 'admin_panel'))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "admin_panel.settings")

import django
django.setup()

# Override Django DB settings for local run (only if not in Docker)
import os
if os.environ.get('DB_HOST') == 'localhost':
    from django.conf import settings
    settings.DATABASES['default']['HOST'] = '127.0.0.1'
    settings.DATABASES['default']['PORT'] = str(DB_PORT)

# --- Export API URL ---
EXPORT_API_URL = os.environ.get("EXPORT_API_URL")
if not EXPORT_API_URL:
    raise RuntimeError(
        "Не задана EXPORT_API_URL. Укажите полный публичный адрес API. "
        "Пример: https://example.com/events/export/"
    )

# --- Export signature secret ---
_EXPORT_SECRET = os.environ.get("EXPORT_SECRET")
if not _EXPORT_SECRET:
    # Для тестов используем fallback
    if os.environ.get('PYTEST_CURRENT_TEST'):
        _EXPORT_SECRET = 'test-export-secret-for-pytest'
    else:
        raise RuntimeError(
            "Не задана EXPORT_SECRET для подписи ссылок экспорта. "
            "Сгенерируйте: python -c 'import secrets; print(secrets.token_urlsafe(32))'"
        )
EXPORT_SECRET = _EXPORT_SECRET

# Предупреждение о localhost в EXPORT_API_URL
if "localhost" in EXPORT_API_URL or "127.0.0.1" in EXPORT_API_URL:
    import warnings
    warnings.warn(
        f"EXPORT_API_URL содержит localhost: {EXPORT_API_URL}. "
        "На телефоне пользователя эта ссылка не будет работать!"
    )
