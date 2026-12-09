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

    def test_create_event_with_valid_args(self):
        """Тест: создание события с валидными аргументами."""
        from handlers.commands import event_create_handler
        import asyncio
        
        update = _make_update(123456789)
        context = Mock()
        context.args = ["Встреча", "2026-12-15", "15:30"]

        # Запускаем async handler в event loop
        asyncio.run(event_create_handler(update, context))

        # Проверяем, что событие создано
        assert Event.objects.filter(
            telegram_id=123456789,
            name="Встреча",
            date=date(2026, 12, 15),
            time=time(15, 30)
        ).exists()
        update.message.reply_text.assert_called()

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

    def test_edit_event_with_all_fields(self):
        """Тест: редактирование события со всеми полями."""
        from handlers.commands import event_edit_handler
        import asyncio
        
        update = _make_update(222333444)
        context = Mock()
        # Нужно >= 4 remaining args: date, time, и минимум 2 слова для названия
        context.args = [str(self.event.id), "2026-12-20", "14:00", "New", "Name"]

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(event_edit_handler(update, context))
        finally:
            loop.close()

        updated = Event.objects.get(id=self.event.id)
        assert updated.name == "New Name"
        assert updated.date == date(2026, 12, 20)
        assert updated.time == time(14, 0)

    def test_edit_event_name_only(self):
        """Тест: редактирование только названия."""
        from handlers.commands import event_edit_handler
        import asyncio
        
        update = _make_update(222333444)
        context = Mock()
        context.args = [str(self.event.id), "Updated Name"]

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(event_edit_handler(update, context))
        finally:
            loop.close()

        updated = Event.objects.get(id=self.event.id)
        assert updated.name == "Updated Name"

    def test_edit_event_not_found(self):
        """Тест: редактирование несуществующего события."""
        from handlers.commands import event_edit_handler
        import asyncio
        
        update = _make_update(222333444)
        context = Mock()
        context.args = ["999999"]

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(event_edit_handler(update, context))
        finally:
            loop.close()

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
        query.edit_message_text = Mock()
        update.callback_query = query
        return update

    def test_confirm_meeting_by_participant(self):
        """Тест: участник подтверждает встречу."""
        from handlers.meetings import meeting_callback_handler
        import asyncio
        
        update = self._make_callback_update(self.participant.telegram_id, f"confirm_{self.meeting.id}")
        
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(meeting_callback_handler(update, Mock()))
        finally:
            loop.close()

        update.callback_query.edit_message_text.assert_called()
        updated = Meeting.objects.get(id=self.meeting.id)
        assert updated.status == Meeting.Status.CONFIRMED

    def test_decline_meeting_by_participant(self):
        """Тест: участник отклоняет встречу."""
        from handlers.meetings import meeting_callback_handler
        import asyncio
        
        update = self._make_callback_update(self.participant.telegram_id, f"decline_{self.meeting.id}")
        
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(meeting_callback_handler(update, Mock()))
        finally:
            loop.close()

        update.callback_query.edit_message_text.assert_called()
        updated = Meeting.objects.get(id=self.meeting.id)
        assert updated.status == Meeting.Status.CANCELLED

    def test_confirm_meeting_by_non_participant(self):
        """Тест: не-участик не может подтвердить встречу."""
        from handlers.meetings import meeting_callback_handler
        import asyncio
        
        update = self._make_callback_update(999888777, f"confirm_{self.meeting.id}")
        
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(meeting_callback_handler(update, Mock()))
        finally:
            loop.close()

        # Должно быть сообщение о запрете
        update.callback_query.edit_message_text.assert_called()
        # Статус не должен измениться
        updated = Meeting.objects.get(id=self.meeting.id)
        assert updated.status == Meeting.Status.PENDING

    def test_meeting_not_found(self):
        """Тест: встреча не найдена."""
        from handlers.meetings import meeting_callback_handler
        import asyncio
        
        update = self._make_callback_update(self.participant.telegram_id, "confirm_999999")
        
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(meeting_callback_handler(update, Mock()))
        finally:
            loop.close()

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
