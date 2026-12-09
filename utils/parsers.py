"""
Парсеры для обработки входных данных.
"""
from events.models import TelegramUser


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
