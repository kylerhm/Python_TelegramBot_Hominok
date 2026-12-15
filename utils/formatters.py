"""
Форматтеры для отображения событий пользователю.
"""
from events.models import TelegramUser


def group_events_by_date(events):
    """Группирует список событий по дате. Возвращает dict {date_str: [events]}."""
    grouped = {}
    for e in events:
        date_str = str(e["date"])
        grouped.setdefault(date_str, []).append(e)
    return grouped


def format_events_text(grouped, title="📅 Календарь:"):
    """Форматирует сгруппированные события в текстовое сообщение."""
    if not grouped:
        return ""
    lines = [title, ""]
    for date_str in sorted(grouped.keys()):
        lines.append(f"📌 {date_str}")
        for e in grouped[date_str]:
            lines.append(f"   ⏰ {e['time']} — {e['name']} (№{e['id']})")
        lines.append("")
    return "\n".join(lines)


def format_public_events_text(events):
    """Форматирует публичные события с именами авторов."""
    if not events:
        return ""
    grouped = group_events_by_date(events)
    # Batch-load all owner names in a single query
    owner_ids = {e["owner_id"] for e in events}
    owners = {u.telegram_id: u.username or u.first_name or "Аноним"
              for u in TelegramUser.objects.filter(telegram_id__in=owner_ids)}
    lines = ["🌍 Общие события:", ""]
    for date_str in sorted(grouped.keys()):
        lines.append(f"📌 {date_str}")
        for e in grouped[date_str]:
            name = owners.get(e["owner_id"], "Аноним")
            lines.append(f"   ⏰ {e['time']} — {e['name']} (от {name})")
        lines.append("")
    return "\n".join(lines)
