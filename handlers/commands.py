"""
Обработчики команд Telegram-бота.
"""
import html
import datetime
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from asgiref.sync import sync_to_async
from django.db.models import F
from events.models import TelegramUser, Meeting
from utils import (
    require_registration, handle_errors, parse_event_id,
    get_owner_name, group_events_by_date, format_events_text,
    format_public_events_text, generate_export_signature,
)
from services import (
    get_user, get_menu_keyboard, COMMANDS_HELP,
    meeting_context, create_context, edit_context, read_context, delete_context,
    STATUS_EMOJI,
    _set_context, _get_context, _delete_context,
)
from config import EXPORT_API_URL, EXPORT_SECRET

# calendar устанавливается динамически в main.py
import services as _services


# --- Обработчики команд ---

async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start."""
    user = update.effective_user
    exists = await sync_to_async(TelegramUser.objects.filter(telegram_id=user.id).exists)()
    if exists:
        await update.message.reply_text(
            f"Привет, {user.first_name}! Вы уже зарегистрированы.\n\n" + COMMANDS_HELP,
            reply_markup=get_menu_keyboard()
        )
    else:
        await update.message.reply_text(
            f"Привет, {user.first_name}! Вы ещё не зарегистрированы.\n"
            f"Используйте /register для регистрации.",
            reply_markup=get_menu_keyboard()
        )


async def register_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /register."""
    from services import register_user
    user = update.effective_user
    username = user.username or user.first_name or str(user.id)
    
    # Проверяем, зарегистрирован ли пользователь
    exists = await sync_to_async(TelegramUser.objects.filter(telegram_id=user.id).exists)()
    if exists:
        await update.message.reply_text(
            f"Вы уже зарегистрированы, {username}!\n\n"
            f"Теперь вам доступны:\n"
            f"/calendar — ваш календарь\n"
            f"/create_event <название> <дата> <время> — создать событие\n"
            f"/my_stats — ваша статистика",
            reply_markup=get_menu_keyboard()
        )
        return
    
    # register_user sync-функция, нужно обернуть
    await sync_to_async(register_user)(user.id, username, user.first_name or "")
    await update.message.reply_text(
        f"Вы успешно зарегистрированы, {username}!\n\n"
        f"Теперь вам доступны:\n"
        f"/calendar — ваш календарь\n"
        f"/create_event <название> <дата> <время> — создать событие\n"
        f"/my_stats — ваша статистика",
        reply_markup=get_menu_keyboard()
    )


async def login_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /login."""
    user = update.effective_user
    tg_user = await sync_to_async(get_user)(user.id)
    if not tg_user:
        await update.message.reply_text("Вы ещё не зарегистрированы. Используйте /register.")
        return

    await update.message.reply_text(
        f"Вы вошли в личный кабинет.\n"
        f"ID: {tg_user.telegram_id}\n"
        f"Имя: {tg_user.username or tg_user.first_name}\n"
        f"Событий создано: {tg_user.events_created}\n"
        f"Событий отредактировано: {tg_user.events_edited}\n"
        f"Событий удалено: {tg_user.events_cancelled}\n\n"
        f"Команды:\n/calendar — мой календарь\n/my_stats — моя статистика"
    )


async def calendar_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /calendar."""
    user = update.effective_user
    exists = await sync_to_async(TelegramUser.objects.filter(telegram_id=user.id).exists)()
    if not exists:
        await update.message.reply_text("Сначала зарегистрируйтесь: /register")
        return

    events = await sync_to_async(_services.calendar.get_all_events)(user.id)
    text = format_events_text(group_events_by_date(events), "📅 Ваш календарь:")
    if not text:
        text = "📅 Ваш календарь пуст. Создайте событие: /create_event <название> <дата> <время>\n\n"

    public_events = await sync_to_async(_services.calendar.get_public_events)(user.id)
    public_text = format_public_events_text(public_events)
    if public_text:
        text += public_text

    if text:
        await update.message.reply_text(text)
    else:
        await update.message.reply_text("")


async def my_stats_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /my_stats."""
    tg_user = await sync_to_async(get_user)(update.effective_user.id)
    await update.message.reply_text(
        f"📊 Ваша статистика:\n\n"
        f"Событий создано: {tg_user.events_created}\n"
        f"Событий отредактировано: {tg_user.events_edited}\n"
        f"Событий удалено: {tg_user.events_cancelled}\n"
    )


async def event_create_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /create_event."""
    if not context.args:
        await update.message.reply_text("Укажите название, дату и время: /create_event <название> <дата> <время>\nПример: /create_event Встреча 2026-11-15 15:30")
        return

    # Последние два аргумента — дата и время, всё остальное — название
    if len(context.args) < 3:
        await update.message.reply_text("Минимум 3 аргумента: название, дата (YYYY-MM-DD) и время (HH:MM).\nПример: /create_event Встреча 2026-11-15 15:30")
        return

    event_name = " ".join(context.args[:-2])
    date_str = context.args[-2]
    time_str = context.args[-1]

    # Валидация формата даты
    try:
        event_date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        await update.message.reply_text("Неверный формат даты. Пример: 2026-11-15")
        return

    # Проверка: дата не в прошлом
    if event_date < datetime.date.today():
        await update.message.reply_text("Нельзя создать событие в прошедшей дате.")
        return

    # Валидация формата времени
    try:
        event_time = datetime.datetime.strptime(time_str, "%H:%M").time()
    except ValueError:
        await update.message.reply_text("Неверный формат времени. Пример: 15:30")
        return

    try:
        event_id = await sync_to_async(_services.calendar.create_event)(
            update.effective_user.id, event_name, event_date, event_time, ""
        )
        await sync_to_async(lambda: TelegramUser.objects.filter(
            telegram_id=update.effective_user.id
        ).update(events_created=F('events_created') + 1))()

        await update.message.reply_text(
            f"Событие «{html.escape(event_name)}» создано на {event_date} в {event_time} (№{event_id})."
        )
    except Exception as e:
        await update.message.reply_text(f"Ошибка при создании события: {e}")


async def event_read_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /read_event."""
    event_id = parse_event_id(context.args)
    event = await sync_to_async(_services.calendar.read_event)(update.effective_user.id, event_id)
    if not event:
        await update.message.reply_text(f"Событие с номером {event_id} не найдено.")
        return

    public_status = "да" if event.get("is_public") else "нет"
    text = (
        f"Событие №{event['id']}\n"
        f"Название: {html.escape(str(event['name']))}\n"
        f"Дата: {html.escape(str(event['date']))}\n"
        f"Время: {html.escape(str(event['time']))}\n"
        f"Описание: {html.escape(str(event['details'] or ''))}\n"
        f"Публичное: {public_status}"
    )
    button_text = "Сделать приватным" if event.get("is_public") else "Сделать публичным"
    keyboard = [[InlineKeyboardButton(button_text, callback_data=f"public_{event_id}")]]
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))


async def event_edit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /edit_event."""
    event_id = parse_event_id(context.args)
    if event_id is None:
        await update.message.reply_text("Укажите ID события: /edit_event <id> [дата] [время] [название]\nПример: /edit_event 1 2026-12-01 10:00 Новое название")
        return

    # Опциональные аргументы: дата, время, название
    remaining = context.args[1:]
    event_name = None
    event_date = None
    event_time = None

    if len(remaining) >= 4:
        # Есть все три опциональных аргумента
        date_str, time_str = remaining[0], remaining[1]
        event_name = " ".join(remaining[2:])

        try:
            event_date = datetime.datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            await update.message.reply_text("Неверный формат даты. Пример: 2026-12-01")
            return

        if event_date < datetime.date.today():
            await update.message.reply_text("Нельзя изменить дату на прошедшую.")
            return

        try:
            event_time = datetime.datetime.strptime(time_str, "%H:%M").time()
        except ValueError:
            await update.message.reply_text("Неверный формат времени. Пример: 10:00")
            return
    elif len(remaining) == 1:
        # Только новое название
        event_name = remaining[0]

    success = await sync_to_async(_services.calendar.edit_event)(
        update.effective_user.id, event_id,
        event_name=event_name,
        event_date=event_date,
        event_time=event_time
    )

    if success:
        await sync_to_async(lambda: TelegramUser.objects.filter(
            telegram_id=update.effective_user.id
        ).update(events_edited=F('events_edited') + 1))()
        await update.message.reply_text(f"Событие {event_id} отредактировано.")
    else:
        await update.message.reply_text(f"Событие с номером {event_id} не найдено или не принадлежит вам.")


async def event_delete_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /delete_event."""
    event_id = parse_event_id(context.args)
    success = await sync_to_async(_services.calendar.delete_event)(update.effective_user.id, event_id)

    if success:
        await sync_to_async(lambda: TelegramUser.objects.filter(
            telegram_id=update.effective_user.id
        ).update(events_cancelled=F('events_cancelled') + 1))()
        await update.message.reply_text(f"Событие {event_id} удалено.")
    else:
        await update.message.reply_text(f"Событие с номером {event_id} не найдено или не принадлежит вам.")


async def event_show_all_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /all_events."""
    events = await sync_to_async(_services.calendar.get_all_events)(update.effective_user.id)
    if events:
        lines = [f"№{e['id']}: {html.escape(str(e['name']))} — {html.escape(str(e['date']))} {html.escape(str(e['time']))}" for e in events]
        await update.message.reply_text("Ваши события:\n" + "\n".join(lines))
    else:
        await update.message.reply_text("У вас пока нет событий.")


async def public_events_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /public_events."""
    events = await sync_to_async(_services.calendar.get_public_events)(update.effective_user.id)
    if not events:
        await update.message.reply_text("Пока нет публичных событий от других пользователей.")
        return

    # Batch-load all owner names
    owner_ids = [ev["owner_id"] for ev in events]
    owners = await sync_to_async(
        lambda: {u.telegram_id: u.username or u.first_name or "Аноним"
                 for u in TelegramUser.objects.filter(telegram_id__in=owner_ids)}
    )()

    lines = []
    for ev in events:
        owner_name = owners.get(ev["owner_id"], "Аноним")
        lines.append(
            f"№{ev['id']} — {html.escape(str(ev['name']))}\n"
            f"  Дата: {html.escape(str(ev['date']))}  Время: {html.escape(str(ev['time']))}\n"
            f"  Автор: {html.escape(str(owner_name))}"
        )
    await update.message.reply_text("🌍 Публичные события других пользователей:\n\n" + "\n\n".join(lines))


async def share_event_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /share_event."""
    event_id = parse_event_id(context.args)
    new_status = await sync_to_async(_services.calendar.toggle_public)(update.effective_user.id, event_id)
    if new_status is None:
        await update.message.reply_text("Событие не найдено или не принадлежит вам.")
    else:
        status = "публичным" if new_status else "приватным"
        await update.message.reply_text(f"Событие №{event_id} стало {status}.")


async def export_events_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /export."""
    user = update.effective_user
    sig_csv = generate_export_signature(user.id, "csv", EXPORT_SECRET)
    sig_json = generate_export_signature(user.id, "json", EXPORT_SECRET)
    keyboard = [[
        InlineKeyboardButton("Скачать в CSV",
            url=f"{EXPORT_API_URL}?format=csv&telegram_id={user.id}&sig={sig_csv}"),
        InlineKeyboardButton("Скачать в JSON",
            url=f"{EXPORT_API_URL}?format=json&telegram_id={user.id}&sig={sig_json}")
    ]]
    await update.message.reply_text("Выберите формат выгрузки:", reply_markup=InlineKeyboardMarkup(keyboard))
