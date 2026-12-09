import hmac
import hashlib
import os
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from .models import Event
import csv

# Секретный ключ для подписи ссылок экспорта
EXPORT_SECRET = os.environ.get(
    'EXPORT_SECRET',
    os.environ.get('SECRET_KEY', 'default-export-secret-change-me')
)


def _verify_export_signature(telegram_id: int, signature: str) -> bool:
    """Проверяет HMAC-SHA256 подпись для ссылки экспорта."""
    expected = hmac.new(
        EXPORT_SECRET.encode('utf-8'),
        str(telegram_id).encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@csrf_exempt
@require_http_methods(["GET"])
def export_events(request):
    telegram_id = request.GET.get('telegram_id')
    signature = request.GET.get('sig')

    if not telegram_id or not signature:
        return HttpResponse("Не указан telegram_id или signature", status=400)

    # Валидация: telegram_id должен быть числом
    try:
        telegram_id_int = int(telegram_id)
    except (ValueError, TypeError):
        return HttpResponse("Неверный формат telegram_id", status=400)

    # Проверка подписи
    if not _verify_export_signature(telegram_id_int, signature):
        return HttpResponse("Неверная подпись", status=403)

    events = Event.objects.filter(telegram_id=telegram_id_int)

    fmt = request.GET.get('format', 'json')

    if fmt == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="events.csv"'
        writer = csv.writer(response)
        writer.writerow(['ID', 'Название', 'Дата', 'Время', 'Описание'])
        for event in events:
            writer.writerow([
                event.id,
                event.name,
                event.date,
                event.time,
                event.details
            ])
        return response

    data = [
        {
            'id': event.id,
            'name': event.name,
            'date': event.date.isoformat(),
            'time': event.time.isoformat(),
            'details': event.details
        }
        for event in events
    ]
    return JsonResponse(data, safe=False)
