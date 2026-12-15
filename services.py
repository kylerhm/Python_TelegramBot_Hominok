"""
Бизнес-логика бота: управление пользователями, контексты, встречи.
"""
import datetime
import html
import logging
import asyncio
from django.utils import timezone
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from events.models import TelegramUser, Meeting, Event

logger = logging.getLogger(__name__)

# Глобальные контексты для многошаговых команд
meeting_context = {}
create_context = {}
edit_context = {}
read_context = {}
delete_context = {}

# Lock для потокобезопасной работы с контекстами
_context_lock = asyncio.Lock()

# Таймаут контекстов в секундах (5 минут)
CONTEXT_TIMEOUT_SECONDS = 300


async def _clean_expired_contexts():
    """Удаляет просроченные контексты."""
    from django.utils import timezone
    now = timezone.now()
    for ctx_dict in (meeting_context, create_context, edit_context, read_context, delete_context):
        expired_ids = [
            uid for uid, data in ctx_dict.items()
            if "expires_at" in data and data["expires_at"] < now
        ]
        for uid in expired_ids:
            del ctx_dict[uid]


async def _get_context(ctx_dict, user_id):
    """Безопасно получает контекст с проверкой таймаута."""
    async with _context_lock:
        await _clean_expired_contexts()
        ctx = ctx_dict.get(user_id)
        if ctx and "expires_at" in ctx and ctx["expires_at"] < timezone.now():
            del ctx_dict[user_id]
            return None
        return ctx


async def _set_context(ctx_dict, user_id, data):
    """Безопасно устанавливает контекст с меткой времени."""
    async with _context_lock:
        data["expires_at"] = timezone.now() + datetime.timedelta(seconds=CONTEXT_TIMEOUT_SECONDS)
        ctx_dict[user_id] = data


async def _delete_context(ctx_dict, user_id):
    """Безопасно удаляет контекст."""
    async with _context_lock:
        ctx_dict.pop(user_id, None)

# Статусы встреч
STATUS_EMOJI = {
    Meeting.Status.PENDING: "⏳",
    Meeting.Status.CONFIRMED: "✅",
    Meeting.Status.CANCELLED: "❌",
}

# Справочные тексты
COMMANDS_HELP = (
    "📋 Доступные команды:\n\n"
    "👤 Регистрация:\n"
    "/register — повторная регистрация\n"
    "/login — вход в личный кабинет\n\n"
    "📅 События:\n"
    "/calendar — мой календарь\n"
    "/create_event <название> <дата> <время> — создать событие\n"
    "/read_event <id> — посмотреть событие\n"
    "/edit_event <id> <дата> <время> <название> — редактировать\n"
    "/delete_event <id> — удалить событие\n"
    "/all_events — все ваши события\n"
    "/share_event <id> — сделать публичным/приватным\n\n"
    "📊 Статистика:\n"
    "/my_stats — моя статистика\n\n"
    "🤝 Встречи:\n"
    "/invite_meeting — пригласить на встречу\n"
    "/my_meetings — мои встречи\n\n"
    "📤 Экспорт:\n"
    "/public_events — публичные события\n"
    "/export — выгрузить события в CSV или JSON"
)


def get_menu_keyboard():
    """Создаёт клавиатуру с основными командами."""
    keyboard = [
        [
            InlineKeyboardButton("📅 Мой календарь", callback_data="menu_calendar"),
            InlineKeyboardButton("📊 Статистика", callback_data="menu_stats"),
        ],
        [
            InlineKeyboardButton("➕ Создать", callback_data="menu_create"),
            InlineKeyboardButton("📋 Все события", callback_data="menu_all"),
        ],
        [
            InlineKeyboardButton("📖 Посмотреть", callback_data="menu_read"),
            InlineKeyboardButton("✏️ Редактировать", callback_data="menu_edit"),
        ],
        [
            InlineKeyboardButton("🗑️ Удалить", callback_data="menu_delete"),
            InlineKeyboardButton("🤝 Встречи", callback_data="menu_meetings"),
        ],
        [
            InlineKeyboardButton("🌍 Публичные", callback_data="menu_public"),
        ],
        [
            InlineKeyboardButton("👤 Регистрация", callback_data="menu_register"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


# --- Управление пользователями ---

def register_user(telegram_id, username, first_name=""):
    """Создание или обновление пользователя."""
    from django.db import connection
    try:
        user, created = TelegramUser.objects.get_or_create(
            telegram_id=telegram_id,
            defaults={"username": username or "", "first_name": first_name or ""}
        )
        if not created:
            if username:
                user.username = username
            if first_name:
                user.first_name = first_name
            user.save()
        logger.info(f"[REGISTER] telegram_id={telegram_id}, created={created}")
        # Проверка: пользователь действительно в БД
        check = TelegramUser.objects.filter(telegram_id=telegram_id).exists()
        logger.info(f"[REGISTER] Verified in DB: {check}")
        return user
    except Exception as e:
        logger.error(f"[REGISTER ERROR] {type(e).__name__}: {e}", exc_info=True)
        return None


def get_user(telegram_id):
    """Получение пользователя по telegram_id."""
    try:
        return TelegramUser.objects.get(telegram_id=telegram_id)
    except TelegramUser.DoesNotExist:
        return None


# --- Логика встреч ---

MEETING_STEPS = ["title", "participant_id", "date", "time"]


def _parse_meeting_input(step, text):
    """Парсит ввод пользователя на каждом шаге."""
    if step == "title":
        return text, None
    if step == "participant_id":
        try:
            return int(text), None
        except ValueError:
            return None, "Нужно ввести число. Попробуйте снова:"
    if step == "date":
        try:
            return datetime.datetime.strptime(text, "%Y-%m-%d").date(), None
        except ValueError:
            return None, "Неверный формат. Пример: 2025-01-15"
    if step == "time":
        try:
            return datetime.datetime.strptime(text, "%H:%M").time(), None
        except ValueError:
            return None, "Неверный формат. Пример: 14:30"
    return None, None


async def _process_meeting_step(update, context, ctx, text):
    """Обрабатывает один шаг создания встречи."""
    step = ctx["step"]
    value, error = _parse_meeting_input(step, text)

    if error:
        update.message.reply_text(error)
        return True

    ctx[step] = value
    next_step = MEETING_STEPS[MEETING_STEPS.index(step) + 1] if step != "time" else None

    if next_step:
        prompts = {
            "participant_id": "Введите Telegram ID участника (число):",
            "date": "Введите дату встречи (ГГГГ-ММ-ДД):",
            "time": "Введите время встречи (ЧЧ:ММ):",
        }
        ctx["step"] = next_step
        update.message.reply_text(prompts[next_step])
        return True

    # Финальный шаг — создаём встречу
    return await _finalize_meeting(update, context, ctx)


async def _finalize_meeting(update, context, ctx):
    """Создаёт встречу и отправляет приглашение."""
    user = update.effective_user
    participant_id = ctx["participant_id"]

    # Валидация: участник существует
    if not TelegramUser.objects.filter(telegram_id=participant_id).exists():
        update.message.reply_text("Пользователь с таким ID не найден.")
        ctx["step"] = "participant_id"
        update.message.reply_text("Введите Telegram ID участника (число):")
        return True

    if not is_user_free(participant_id, ctx["date"], ctx["time"]):
        update.message.reply_text("Участник занят в это время. Выберите другое время.")
        ctx["step"] = "date"
        update.message.reply_text("Введите новую дату (ГГГГ-ММ-ДД):")
        return True

    organizer_name = user.username or user.first_name or str(user.id)

    # Получаем имя участника
    try:
        participant = TelegramUser.objects.get(telegram_id=participant_id)
        participant_name = participant.username or participant.first_name or str(participant_id)
    except TelegramUser.DoesNotExist:
        participant_name = ""

    meeting = Meeting.objects.create(
        title=html.escape(ctx["title"]),
        date=ctx["date"],
        time=ctx["time"],
        organizer_id=user.id,
        organizer_name=html.escape(organizer_name),
        participant_id=participant_id,
        participant_name=participant_name,
        status=Meeting.Status.PENDING
    )

    keyboard = [[
        InlineKeyboardButton("Подтвердить", callback_data=f"confirm_{meeting.id}"),
        InlineKeyboardButton("Отклонить", callback_data=f"decline_{meeting.id}"),
    ]]

    try:
        context.bot.send_message(
            chat_id=ctx["participant_id"],
            text=(
                f"Вас приглашают на встречу!\n\n"
                f"Название: {html.escape(ctx['title'])}\n"
                f"Организатор: {html.escape(organizer_name)}\n"
                f"Дата: {html.escape(str(ctx['date']))}\n"
                f"Время: {html.escape(str(ctx['time']))}\n\n"
                f"Подтверждаете или отклоняете?"
            ),
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        update.message.reply_text(f"Приглашение отправлено пользователю {ctx['participant_id']}.")
    except Exception as e:
        update.message.reply_text(
            f"Не удалось отправить приглашение. "
            f"Возможно, пользователь не запускал бота. Ошибка: {e}"
        )

    await _delete_context(meeting_context, user.id)
    return True


def is_user_free(telegram_id, meeting_date, meeting_time):
    """Проверка свободности участника в указанное время."""
    return not Meeting.objects.filter(
        participant_id=telegram_id,
        date=meeting_date,
        time=meeting_time,
        status__in=[Meeting.Status.PENDING, Meeting.Status.CONFIRMED]
    ).exists()


def update_bot_statistics():
    """Обновляет сводную статистику бота на текущую дату."""
    from events.models import BotStatistics
    from django.utils import timezone
    from django.db.models import Count, Sum

    today = timezone.now().date()
    user_count = TelegramUser.objects.count()
    event_count = Event.objects.count()

    total_edited = TelegramUser.objects.aggregate(Sum('events_edited'))['events_edited__sum'] or 0
    total_cancelled = TelegramUser.objects.aggregate(Sum('events_cancelled'))['events_cancelled__sum'] or 0

    stats, created = BotStatistics.objects.get_or_create(date=today)
    stats.user_count = user_count
    stats.event_count = event_count
    stats.edited_events = total_edited
    stats.cancelled_events = total_cancelled
    stats.save()
    return stats
