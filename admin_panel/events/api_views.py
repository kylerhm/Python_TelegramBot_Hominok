from rest_framework import viewsets, permissions
from rest_framework.permissions import IsAuthenticated
from rest_framework import mixins
from .models import Event, TelegramUser, Meeting, BotStatistics
from .serializers import EventSerializer, TelegramUserSerializer, MeetingSerializer, BotStatisticsSerializer


class IsAdminOrReadOnly(permissions.BasePermission):
    """Разрешение: чтение всем аутентифицированным, запись только админам."""
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return request.user and request.user.is_authenticated
        return request.user and request.user.is_authenticated and request.user.is_staff


class IsOwnerOrReadOnly(permissions.BasePermission):
    """Разрешение только владельцу объекта."""
    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        tg_user = getattr(request.user, 'telegram_user', None)
        if tg_user is None:
            return False
        tg_id = tg_user.telegram_id
        if hasattr(obj, 'telegram_id'):
            return obj.telegram_id == tg_id
        if hasattr(obj, 'organizer_id'):
            return obj.organizer_id == tg_id
        if hasattr(obj, 'participant_id'):
            return obj.participant_id == tg_id
        return False


class EventViewSet(viewsets.ModelViewSet):
    queryset = Event.objects.all()
    serializer_class = EventSerializer
    permission_classes = [IsAuthenticated, IsOwnerOrReadOnly]

    def get_queryset(self):
        tg_user = getattr(self.request.user, 'telegram_user', None)
        if tg_user is None:
            return Event.objects.none()
        return Event.objects.filter(telegram_id=tg_user.telegram_id)

    def perform_create(self, serializer):
        """Устанавливает telegram_id из аутентифицированного пользователя."""
        tg_user = getattr(self.request.user, 'telegram_user', None)
        if not tg_user:
            raise PermissionDenied("Пользователь не связан с Telegram")
        serializer.save(telegram_id=tg_user.telegram_id)


class TelegramUserViewSet(viewsets.ModelViewSet):
    """ViewSet для управления пользователями.

    Чтение доступно всем аутентифицированным.
    Запись/удаление — только staff.
    """
    queryset = TelegramUser.objects.all()
    serializer_class = TelegramUserSerializer
    permission_classes = [IsAuthenticated, IsAdminOrReadOnly]

    def get_queryset(self):
        tg_user = getattr(self.request.user, 'telegram_user', None)
        if tg_user is None:
            return TelegramUser.objects.none()
        # Staff могут управлять всеми пользователями
        if self.request.user.is_staff:
            return TelegramUser.objects.all()
        return TelegramUser.objects.filter(telegram_id=tg_user.telegram_id)


class MeetingViewSet(viewsets.ModelViewSet):
    """ViewSet для встреч.

    Чтение/запись только для организатора или участника.
    """
    queryset = Meeting.objects.all()
    serializer_class = MeetingSerializer
    permission_classes = [IsAuthenticated, IsOwnerOrReadOnly]

    def get_queryset(self):
        tg_user = getattr(self.request.user, 'telegram_user', None)
        if tg_user is None:
            return Meeting.objects.none()
        user_id = tg_user.telegram_id
        return Meeting.objects.filter(
            participant_id=user_id
        ) | Meeting.objects.filter(
            organizer_id=user_id
        )

    def perform_create(self, serializer):
        """Устанавливает организатора из аутентифицированного пользователя."""
        tg_user = getattr(self.request.user, 'telegram_user', None)
        if not tg_user:
            raise PermissionDenied("Пользователь не связан с Telegram")
        serializer.save(organizer_id=tg_user.telegram_id)


class BotStatisticsViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """API ViewSet для статистики бота.

    Статистика доступна всем аутентифицированным пользователям.
    Запись/удаление — только staff.
    """
    queryset = BotStatistics.objects.all()
    serializer_class = BotStatisticsSerializer
    permission_classes = [IsAuthenticated, IsAdminOrReadOnly]
