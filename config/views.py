import logging
import redis
from django.conf import settings
from django.db import connection
from django.http import JsonResponse


logger = logging.getLogger(__name__)


def health(request) -> JsonResponse:
    status_data = {}
    is_healthy = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        status_data["db"] = "ok"
    except Exception:
        logger.exception("Health check failed: database is unreachable")
        status_data["db"] = "fail"
        is_healthy = False
    try:
        redis_url = settings.CELERY_BROKER_URL
        client = redis.from_url(redis_url, socket_connect_timeout=2)
        client.ping()
        client.close()
        status_data["redis"] = "ok"
    except Exception:
        logger.exception("Health check failed: redis is unreachable")
        status_data["redis"] = "fail"
        is_healthy = False

    status_code = 200 if is_healthy else 503
    return JsonResponse(status_data, status=status_code)
