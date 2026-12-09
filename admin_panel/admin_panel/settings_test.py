"""
Django settings for testing — использует SQLite.
"""
from .settings import *  # noqa: F401, F403

# Переопределяем БД на SQLite для тестов
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

# Отключаем SSL redirect для тестов
SECURE_SSL_REDIRECT = False
