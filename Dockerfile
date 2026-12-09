# =============================================================================
# Dockerfile для веб-приложения (Django Admin Panel)
# =============================================================================

# Базовый образ с Python 3.12
FROM python:3.12-slim

# Переменные окружения для Python
# PYTHONDONTWRITEBYTECODE — не создавать .pyc файлы
# PYTHONUNBUFFERED — выводить логи сразу (без буферизации)
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Рабочая директория в контейнере
WORKDIR /app

# Установка системных зависимостей для psycopg2 (работа с PostgreSQL)
RUN apt-get update && apt-get install -y libpq-dev gcc && rm -rf /var/lib/apt/lists/*

# Копирование файлов зависимостей (оптимизация кэша Docker)
COPY requirements.txt .

# Установка Python-зависимостей
RUN pip install --no-cache-dir -r requirements.txt

# Копирование только нужных файлов приложения (без .env, тестов, docs)
COPY admin_panel/ admin_panel/
COPY handlers/ handlers/
COPY utils/ utils/
COPY .env.example .
COPY conftest.py pytest.ini ./

# Проверка здоровья контейнера (каждые 30 секунд)
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
  CMD python admin_panel/manage.py check --fail-level=WARNING || exit 1

# Команда запуска Django-сервера
CMD ["python", "admin_panel/manage.py", "runserver", "0.0.0.0:8000"]
