"""
Конфигурация pytest: загрузка .env перед инициализацией Django.
Использует SQLite для тестов, чтобы не зависеть от PostgreSQL.
"""
import os
import sys
from pathlib import Path

# Устанавливаем переменные окружения ДО загрузки Django settings
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "123456:ABC-DEF_test_token_for_pytest")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only-not-for-production")
os.environ.setdefault("EXPORT_SECRET", "test-export-secret-for-pytest")
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_NAME", "test_db")
os.environ.setdefault("DB_USER", "test_user")
os.environ.setdefault("DB_PASSWORD", "test_pass")
os.environ.setdefault("DJANGO_DEBUG", "True")
os.environ.setdefault("EXPORT_API_URL", "http://localhost:8000/events/export/")
os.environ.setdefault("DJANGO_TESTING", "1")
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "1")


def pytest_configure(config):
    """Загружаем .env если переменные ещё не установлены."""
    from dotenv import load_dotenv
    _env_path = Path(__file__).parent / ".env"
    if not _env_path.exists():
        _env_path = Path(__file__).parent.parent / ".env"
    load_dotenv(_env_path, override=False)


# Добавляем путь к проекту
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "admin_panel"))


import pytest


@pytest.fixture(autouse=True)
def setup_calendar():
    """Автоматически устанавливает calendar в services для всех тестов."""
    from models import Calendar
    import services
    services.calendar = Calendar()
    yield
