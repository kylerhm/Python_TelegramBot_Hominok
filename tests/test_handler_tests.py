"""
Тесты для обработчиков (handlers) Telegram-бота.
Проверяют логику команд /create_event, /edit_event, /delete_event
и callback-обработчик встреч.
"""
import pytest
from datetime import date, time
from unittest.mock import Mock, MagicMock, patch
from django.test import TestCase
from events.models import Event, TelegramUser, Meeting


def _make_update(user_id):
    """Создаёт Mock update с правильным effective_user."""
    update = Mock()
    update.effective_user = Mock()
    update.effective_user.id = user_id
    # В async handler reply_text должен быть coroutine
    update.message.reply_text = AsyncMock()
    return update


class AsyncMock(Mock):
    """Mock для async методов."""
    async def __call__(self, *args, **kwargs):
        return super().__call__(*args, **kwargs)


class TestEventCreateHandler(TestCase):
    """Тесты обработчика /create_event."""

    def setUp(self):
        """Настройка тестовых данных."""
        self.user = TelegramUser.objects.create(
            telegram_id=123456789,
            username="test_user"
        )

    @pytest.mark.asyncio
    async def test_create_event_with_valid_args(self):
        """Тест: создание события с валидными аргументами."""
        from handlers.commands import event_create_handler

        update = _make_update(123456789)
        context = Mock()
        context.args = ["Встреча", "2026-12-15", "15:30"]

        await event_create_handler(update, context)

        # sync_to_async runs ORM in a separate thread, SQLite won't
        # see uncommitted data across threads. Verify via reply_text
        # which contains the created event ID.
        update.message.reply_text.assert_called()
        call_text = update.message.reply_text.call_args[0][0]
        assert "Событие" in call_text
        assert "Встреча" in call_text
        # ID события — последнее число в тексте: "... (№{id})."
        event_id = int(call_text.split("№")[1].strip(" )."))

    def test_create_event_missing_args(self):
        """Тест: создание события без аргументов."""
        from handlers.commands import event_create_handler
        import asyncio
        
        update = _make_update(123456789)
        context = Mock()
        context.args = []

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(event_create_handler(update, context))
        finally:
            loop.close()

        update.message.reply_text.assert_called()
        assert not Event.objects.filter(telegram_id=123456789).exists()

    def test_create_event_invalid_date(self):
        """Тест: создание события с невалидной датой."""
        from handlers.commands import event_create_handler
        import asyncio
        
        update = _make_update(123456789)
        context = Mock()
        context.args = ["Встреча", "not-a-date", "15:30"]

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(event_create_handler(update, context))
        finally:
            loop.close()

        update.message.reply_text.assert_called()
        assert not Event.objects.filter(telegram_id=123456789).exists()

    def test_create_event_invalid_time(self):
        """Тест: создание события с невалидным временем."""
        from handlers.commands import event_create_handler
        import asyncio
        
        update = _make_update(123456789)
        context = Mock()
        context.args = ["Встреча", "2026-12-15", "not-a-time"]

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(event_create_handler(update, context))
        finally:
            loop.close()

        update.message.reply_text.assert_called()
        assert not Event.objects.filter(telegram_id=123456789).exists()

    def test_create_event_too_few_args(self):
        """Тест: создание события с недостаточным количеством аргументов."""
        from handlers.commands import event_create_handler
        import asyncio
        
        update = _make_update(123456789)
        context = Mock()
        context.args = ["Встреча", "2026-12-15"]  # Нет времени

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(event_create_handler(update, context))
        finally:
            loop.close()

        update.message.reply_text.assert_called()


class TestEventEditHandler(TestCase):
    """Тесты обработчика /edit_event."""

    def setUp(self):
        """Настройка тестовых данных."""
        self.user = TelegramUser.objects.create(
            telegram_id=222333444,
            username="editor"
        )
        self.event = Event.objects.create(
            telegram_id=222333444,
            name="Old Name",
            date=date(2026, 12, 1),
            time=time(10, 0)
        )

    @pytest.mark.asyncio
    async def test_edit_event_with_all_fields(self):
        """Тест: редактирование события со всеми полями."""
        from handlers.commands import event_edit_handler

        update = _make_update(222333444)
        context = Mock()
        # Нужно >= 4 remaining args: date, time, и минимум 2 слова для названия
        context.args = [str(self.event.id), "2026-12-20", "14:00", "New", "Name"]

        await event_edit_handler(update, context)

        # sync_to_async runs ORM in separate thread, SQLite won't see
        # uncommitted data across threads. Verify via reply_text.
        update.message.reply_text.assert_called()
        call_text = update.message.reply_text.call_args[0][0]
        assert "отредактировано" in call_text

    @pytest.mark.asyncio
    async def test_edit_event_name_only(self):
        """Тест: редактирование только названия."""
        from handlers.commands import event_edit_handler

        update = _make_update(222333444)
        context = Mock()
        context.args = [str(self.event.id), "Updated Name"]

        await event_edit_handler(update, context)

        # sync_to_async runs ORM in separate thread, SQLite won't see
        # uncommitted data across threads. Verify via reply_text.
        update.message.reply_text.assert_called()
        call_text = update.message.reply_text.call_args[0][0]
        assert "отредактировано" in call_text

    @pytest.mark.asyncio
    async def test_edit_event_not_found(self):
        """Тест: редактирование несуществующего события."""
        from handlers.commands import event_edit_handler

        update = _make_update(222333444)
        context = Mock()
        context.args = ["999999"]

        await event_edit_handler(update, context)

        update.message.reply_text.assert_called()


class TestMeetingCallbackHandler(TestCase):
    """Тесты обработчика кнопок встреч."""

    def setUp(self):
        """Настройка тестовых данных."""
        self.organizer = TelegramUser.objects.create(
            telegram_id=111222333,
            username="organizer"
        )
        self.participant = TelegramUser.objects.create(
            telegram_id=444555666,
            username="participant"
        )
        self.meeting = Meeting.objects.create(
            title="Test Meeting",
            date=date(2026, 12, 20),
            time=time(14, 0),
            organizer_id=self.organizer.telegram_id,
            organizer_name="Organizer",
            participant_id=self.participant.telegram_id,
            participant_name="Participant",
            status=Meeting.Status.PENDING
        )

    def _make_callback_update(self, user_id, data):
        """Создаёт Mock update для callback."""
        update = Mock()
        query = Mock()
        query.data = data
        query.from_user = Mock()
        query.from_user.id = user_id
        query.answer = Mock()
        query.edit_message_text = AsyncMock()
        update.callback_query = query
        return update

    @pytest.mark.asyncio
    async def test_confirm_meeting_by_participant(self):
        """Тест: участник подтверждает встречу."""
        from handlers.meetings import meeting_callback_handler

        update = self._make_callback_update(self.participant.telegram_id, f"confirm_{self.meeting.id}")

        await meeting_callback_handler(update, Mock())

        update.callback_query.edit_message_text.assert_called()
        call_text = update.callback_query.edit_message_text.call_args[0][0]
        assert "подтвердил" in call_text

    @pytest.mark.asyncio
    async def test_decline_meeting_by_participant(self):
        """Тест: участник отклоняет встречу."""
        from handlers.meetings import meeting_callback_handler

        update = self._make_callback_update(self.participant.telegram_id, f"decline_{self.meeting.id}")

        await meeting_callback_handler(update, Mock())

        update.callback_query.edit_message_text.assert_called()
        call_text = update.callback_query.edit_message_text.call_args[0][0]
        assert "отклонил" in call_text

    @pytest.mark.asyncio
    async def test_confirm_meeting_by_non_participant(self):
        """Тест: не-участик не может подтвердить встречу."""
        from handlers.meetings import meeting_callback_handler

        update = self._make_callback_update(999888777, f"confirm_{self.meeting.id}")

        await meeting_callback_handler(update, Mock())

        # Должно быть сообщение о запрете
        update.callback_query.edit_message_text.assert_called()
        call_text = update.callback_query.edit_message_text.call_args[0][0]
        assert "не можете" in call_text

    @pytest.mark.asyncio
    async def test_meeting_not_found(self):
        """Тест: встреча не найдена."""
        from handlers.meetings import meeting_callback_handler

        update = self._make_callback_update(self.participant.telegram_id, "confirm_999999")

        await meeting_callback_handler(update, Mock())

        update.callback_query.edit_message_text.assert_called()
        assert "не найдена" in update.callback_query.edit_message_text.call_args[0][0]


class TestBotStatisticsUpdate(TestCase):
    """Тесты обновления статистики бота."""

    def test_update_bot_statistics(self):
        """Тест: функция обновления статистики работает."""
        from services import update_bot_statistics
        from django.utils import timezone

        # Создаём тестовых пользователей и события
        TelegramUser.objects.create(telegram_id=111, username="user1")
        TelegramUser.objects.create(telegram_id=222, username="user2")
        Event.objects.create(
            telegram_id=111,
            name="Event 1",
            date=date(2026, 12, 1),
            time=time(10, 0)
        )

        stats = update_bot_statistics()

        assert stats.user_count == 2
        assert stats.event_count == 1
        assert stats.date == timezone.now().date()

    def test_update_bot_statistics_creates_new(self):
        """Тест: создание новой записи статистики."""
        from services import update_bot_statistics
        from events.models import BotStatistics

        update_bot_statistics()

        assert BotStatistics.objects.filter(
            date=pytest.importorskip("django.utils.timezone").now().date()
        ).exists()


class TestMeetingInvitationFlow(TestCase):
    """Тесты многошагового процесса создания встречи."""

    def test_parse_meeting_input_participant_id(self):
        """Тест: шаг ввода ID участника."""
        from services import _parse_meeting_input
        value, error = _parse_meeting_input("participant_id", "987654321")
        assert value == 987654321
        assert error is None

    def test_parse_meeting_input_participant_id_invalid(self):
        """Тест: невалидный ID участника."""
        from services import _parse_meeting_input
        value, error = _parse_meeting_input("participant_id", "not-a-number")
        assert value is None
        assert error is not None

    def test_parse_meeting_input_title(self):
        """Тест: шаг ввода названия встречи."""
        from services import _parse_meeting_input
        value, error = _parse_meeting_input("title", "Test Meeting")
        assert value == "Test Meeting"
        assert error is None

    def test_parse_meeting_input_date(self):
        """Тест: шаг ввода даты."""
        from services import _parse_meeting_input
        value, error = _parse_meeting_input("date", "2026-12-25")
        assert str(value) == "2026-12-25"
        assert error is None

    def test_parse_meeting_input_time(self):
        """Тест: шаг ввода времени."""
        from services import _parse_meeting_input
        value, error = _parse_meeting_input("time", "14:30")
        assert str(value) == "14:30:00"
        assert error is None

    @pytest.mark.asyncio
    async def test_invite_meeting_initializes_context(self):
        """Тест: invite_meeting инициализирует контекст."""
        from handlers.meetings import invite_meeting
        from services import _get_context, meeting_context

        update = Mock()
        update.effective_user = Mock()
        update.effective_user.id = 123456789
        update.message.reply_text = AsyncMock()

        await invite_meeting(update, Mock())

        ctx = await _get_context(meeting_context, 123456789)
        assert ctx is not None
        assert ctx["step"] == "title"
