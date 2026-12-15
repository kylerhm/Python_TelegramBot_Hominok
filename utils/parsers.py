"""
Парсеры и утилиты для обработки входных данных.
"""
import hmac
import hashlib
from events.models import TelegramUser


def generate_export_signature(telegram_id: int, fmt: str, secret: str) -> str:
    """Генерирует HMAC-SHA256 подпись для ссылки экспорта."""
    payload = f"{telegram_id}:{fmt}"
    return hmac.new(secret.encode('utf-8'), payload.encode('utf-8'), hashlib.sha256).hexdigest()


def verify_export_signature(telegram_id: int, fmt: str, signature: str, secret: str) -> bool:
    """Проверяет HMAC-SHA256 подпись для ссылки экспорта."""
    expected = generate_export_signature(telegram_id, fmt, secret)
    return hmac.compare_digest(expected, signature)


def parse_event_id(args):
    """Парсит ID события из аргументов команды. Возвращает None при ошибке."""
    if not args:
        return None
    try:
        return int(args[0])
    except (ValueError, TypeError):
        return None


def get_owner_name(owner_id):
    """Возвращает имя пользователя по telegram_id или 'Аноним'."""
    try:
        owner = TelegramUser.objects.only('username', 'first_name').get(telegram_id=owner_id)
        return owner.username or owner.first_name or "Аноним"
    except TelegramUser.DoesNotExist:
        return "Аноним"
