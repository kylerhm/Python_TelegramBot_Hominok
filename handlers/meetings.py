"""
Обработчики встреч: приглашения, ответы на приглашения, текстовые сообщения.
"""
import datetime
import html
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from asgiref.sync import sync_to_async
from events.models import Meeting
from services import (
    meeting_context, create_context, edit_context, read_context, delete_context,
    get_user, get_menu_keyboard,
    _process_meeting_step, _finalize_meeting, STATUS_EMOJI,
    _set_context, _get_context, _delete_context,
)

# calendar устанавливается динамически в main.py
import services as _services


def invite_meeting(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало создания встречи."""
    user = update.effective_user
    _set_context(meeting_context, user.id, {"step": "title"})
    update.message.reply_text("Создание встречи.\nВведите название встречи:")


async def my_meetings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /my_meetings."""
    user = update.effective_user
    meetings = await sync_to_async(Meeting.objects.filter)(
        participant_id=user.id,
        status__in=[Meeting.Status.PENDING, Meeting.Status.CONFIRMED]
    ).order_by('date', 'time')

    if not meetings:
        await update.message.reply_text("У вас нет запланированных встреч.")
        return

    lines = ["Ваши встречи:\n"]
    for m in meetings:
        emoji = STATUS_EMOJI.get(m.status, "•")
        lines.append(
            f"{emoji} {html.escape(m.title)}\n"
            f"   Дата: {html.escape(str(m.date))}  Время: {html.escape(str(m.time))}\n"
            f"   Организатор: {html.escape(m.organizer_name)}\n"
            f"   Статус: {html.escape(m.get_status_display())}\n"
        )
    await update.message.reply_text("\n".join(lines))


def meeting_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик текстовых сообщений для встреч."""
    user = update.effective_user
    ctx = _get_context(meeting_context, user.id)
    if ctx is None:
        return False
    return _process_meeting_step(update, context, ctx, update.message.text)


async def meeting_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик кнопок подтверждения/отклонения встречи."""
    query = update.callback_query
    try:
        await query.answer()
    except Exception:
        pass  # Кнопка истекла или невалидна

    try:
        parts = query.data.split("_")
        if len(parts) != 2 or parts[0] not in ("confirm", "decline"):
            await query.edit_message_text("Неверный формат команды.")
            return
        action = parts[0]
        meeting_id = int(parts[1])
    except (ValueError, IndexError):
        await query.edit_message_text("Неверный формат команды.")
        return

    try:
        meeting = await sync_to_async(Meeting.objects.get)(id=meeting_id)
    except Meeting.DoesNotExist:
        await query.edit_message_text("Встреча не найдена.")
        return

    # Проверка: кнопку нажал именно приглашённый участник
    if query.from_user.id != meeting.participant_id:
        await query.edit_message_text("Вы не можете изменить статус этой встречи.")
        return

    if action == "confirm":
        meeting.status = Meeting.Status.CONFIRMED
        await sync_to_async(meeting.save)()
        await query.edit_message_text("Вы подтвердили встречу!")
        await _notify_organizer(context, meeting, "подтвердил")
    elif action == "decline":
        meeting.status = Meeting.Status.CANCELLED
        await sync_to_async(meeting.save)()
        await query.edit_message_text("Вы отклонили встречу.")
        await _notify_organizer(context, meeting, "отклонил")


async def _notify_organizer(context: ContextTypes.DEFAULT_TYPE, meeting, action):
    """Отправляет уведомление организатору о решении участника."""
    try:
        await context.bot.send_message(
            chat_id=meeting.organizer_id,
            text=f"Участник {action} встречу «{html.escape(meeting.title)}» "
                 f"на {html.escape(str(meeting.date))} в {html.escape(str(meeting.time))}."
        )
    except Exception:
        pass


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик текстовых сообщений для многошаговых команд."""
    from events.models import TelegramUser
    user = update.effective_user

    # Проверка регистрации
    exists = await sync_to_async(TelegramUser.objects.filter(telegram_id=user.id).exists)()
    if not exists:
        return False

    # Просмотр события
    ctx = _get_context(read_context, user.id)
    if ctx is not None:
        text = update.message.text.strip()
        try:
            event_id = int(text)
            event = await sync_to_async(_services.calendar.read_event)(user.id, event_id)
            if event:
                public_status = "да" if event.get("is_public") else "нет"
                text_response = (
                    f"Событие №{event['id']}\n"
                    f"Название: {html.escape(str(event['name']))}\n"
                    f"Дата: {html.escape(str(event['date']))}\n"
                    f"Время: {html.escape(str(event['time']))}\n"
                    f"Описание: {html.escape(str(event['details'] or ''))}\n"
                    f"Публичное: {public_status}"
                )
                button_text = "Сделать приватным" if event.get("is_public") else "Сделать публичным"
                keyboard = [[InlineKeyboardButton(button_text, callback_data=f"public_{event_id}")]]
                await update.message.reply_text(text_response, reply_markup=InlineKeyboardMarkup(keyboard))
            else:
                await update.message.reply_text(
                    f"❌ Событие с номером {event_id} не найдено.",
                    reply_markup=get_menu_keyboard()
                )
        except ValueError:
            await update.message.reply_text(
                "❌ Неверный формат. Введите только число (ID события).",
                reply_markup=get_menu_keyboard()
            )
        _delete_context(read_context, user.id)
        return

    # Удаление события
    ctx = _get_context(delete_context, user.id)
    if ctx is not None:
        text = update.message.text.strip()
        try:
            event_id = int(text)
            success = await sync_to_async(_services.calendar.delete_event)(user.id, event_id)

            if success:
                tg_user = await sync_to_async(get_user)(user.id)
                if tg_user:
                    await sync_to_async(lambda: setattr(tg_user, 'events_cancelled', tg_user.events_cancelled + 1))()
                    await sync_to_async(tg_user.save)()

                await update.message.reply_text(
                    f"✅ Событие №{event_id} удалено.",
                    reply_markup=get_menu_keyboard()
                )
            else:
                await update.message.reply_text(
                    f"❌ Событие с номером {event_id} не найдено или не принадлежит вам.",
                    reply_markup=get_menu_keyboard()
                )
        except ValueError:
            await update.message.reply_text(
                "❌ Неверный формат. Введите только число (ID события).",
                reply_markup=get_menu_keyboard()
            )
        _delete_context(delete_context, user.id)
        return

    # Создание события
    ctx = _get_context(create_context, user.id)
    if ctx is not None:
        text = update.message.text.strip()
        parts = text.split()

        if len(parts) >= 3:
            event_name = " ".join(parts[:-2])
            event_date_str = parts[-2]
            event_time_str = parts[-1]

            # Валидация даты
            try:
                event_date = datetime.datetime.strptime(event_date_str, "%Y-%m-%d").date()
            except ValueError:
                await update.message.reply_text(
                    "Неверный формат даты. Пример: 2026-11-15",
                    reply_markup=get_menu_keyboard()
                )
                return

            if event_date < datetime.date.today():
                await update.message.reply_text(
                    "Нельзя создать событие в прошедшей дате.",
                    reply_markup=get_menu_keyboard()
                )
                return

            # Валидация времени
            try:
                datetime.datetime.strptime(event_time_str, "%H:%M")
            except ValueError:
                await update.message.reply_text(
                    "Неверный формат времени. Пример: 15:30",
                    reply_markup=get_menu_keyboard()
                )
                return

            try:
                event_id = await sync_to_async(_services.calendar.create_event)(
                    user.id, event_name, event_date_str, event_time_str, ""
                )
                tg_user = await sync_to_async(get_user)(user.id)
                if tg_user:
                    await sync_to_async(lambda: setattr(tg_user, 'events_created', tg_user.events_created + 1))()
                    await sync_to_async(tg_user.save)()

                await update.message.reply_text(
                    f"✅ Событие «{html.escape(event_name)}» создано на {html.escape(event_date)} в {html.escape(event_time)} (№{event_id}).",
                    reply_markup=get_menu_keyboard()
                )
            except Exception as e:
                await update.message.reply_text(
                    f"❌ Ошибка при создании события: {e}",
                    reply_markup=get_menu_keyboard()
                )
        else:
            await update.message.reply_text(
                "Недостаточно данных. Введите название, дату и время:\n"
                "Пример: Встреча 2026-11-15 15:30",
                reply_markup=get_menu_keyboard()
            )
        _delete_context(create_context, user.id)
        return

    # Редактирование события
    ctx = _get_context(edit_context, user.id)
    if ctx is not None:
        text = update.message.text.strip()
        parts = text.split()

        if len(parts) >= 4:
            try:
                event_id = int(parts[0])
            except ValueError:
                await update.message.reply_text(
                    "❌ Неверный формат ID. Введите число.",
                    reply_markup=get_menu_keyboard()
                )
                return

            event_date_str = parts[1]
            event_time_str = parts[2]
            event_name = " ".join(parts[3:])

            # Валидация даты
            try:
                event_date = datetime.datetime.strptime(event_date_str, "%Y-%m-%d").date()
            except ValueError:
                await update.message.reply_text(
                    "Неверный формат даты. Пример: 2026-12-01",
                    reply_markup=get_menu_keyboard()
                )
                return

            if event_date < datetime.date.today():
                await update.message.reply_text(
                    "Нельзя изменить дату на прошедшую.",
                    reply_markup=get_menu_keyboard()
                )
                return

            # Валидация времени
            try:
                datetime.datetime.strptime(event_time_str, "%H:%M")
            except ValueError:
                await update.message.reply_text(
                    "Неверый формат времени. Пример: 10:00",
                    reply_markup=get_menu_keyboard()
                )
                return

            try:
                success = await sync_to_async(_services.calendar.edit_event)(
                    user.id, event_id,
                    event_name=event_name,
                    event_date=event_date,
                    event_time=event_time
                )

                if success:
                    tg_user = await sync_to_async(get_user)(user.id)
                    if tg_user:
                        await sync_to_async(lambda: setattr(tg_user, 'events_edited', tg_user.events_edited + 1))()
                        await sync_to_async(tg_user.save)()

                    await update.message.reply_text(
                        f"✅ Событие №{event_id} отредактировано:\n"
                        f"Название: {html.escape(event_name)}\n"
                        f"Дата: {html.escape(event_date)}\n"
                        f"Время: {html.escape(event_time)}",
                        reply_markup=get_menu_keyboard()
                    )
                else:
                    await update.message.reply_text(
                        f"❌ Событие с номером {event_id} не найдено или не принадлежит вам.",
                        reply_markup=get_menu_keyboard()
                    )
            except ValueError:
                await update.message.reply_text(
                    "❌ Неверный формат ID. Введите число.",
                    reply_markup=get_menu_keyboard()
                )
            except Exception as e:
                await update.message.reply_text(
                    f"❌ Ошибка при редактировании: {e}",
                    reply_markup=get_menu_keyboard()
                )
        else:
            await update.message.reply_text(
                "Недостаточно данных. Введите ID, дату, время и название:\n"
                "Пример: 1 2026-12-01 10:00 Новое название",
                reply_markup=get_menu_keyboard()
            )
        _delete_context(edit_context, user.id)
        return

    # Обработка встреч
    meeting_message_handler(update, context)
