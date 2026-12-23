from celery import shared_task
from django.db import OperationalError
import logging
from datetime import datetime, timedelta
from django.utils import timezone
from .enums import Phase
from .models import Game
from django.db.models import Q


logger = logging.getLogger(__name__)


@shared_task(bind=True, autoretry_for=(OperationalError,), retry_backoff=2, max_retries=3)
def advance_phase_task(self, game_id: int, expected_version: int) -> bool:
    from . import services
    return services.advance_phase(game_id=game_id, expected_version=expected_version)


def schedule_phase_timer(game_id: int, version: int, ends_at: datetime | None) -> None:
    if ends_at is None:
        return
    if timezone.is_naive(ends_at):
        raise ValueError("ends_at must be timezone-aware")
    try:
        advance_phase_task.apply_async(args=[game_id, version], eta=ends_at)
    except OperationalError:
        logger.exception("schedule_phase_timer failed for game %s", game_id)


@shared_task
def advance_overdue_games() -> int:
    from . import services
    overdue = Game.objects.filter(phase__in=[Phase.NIGHT, Phase.DAY_DISCUSSION, Phase.DAY_VOTING], phase_ends_at__lt=timezone.now()-timedelta(seconds=3)).values_list("id", "phase_version")
    advanced = 0
    for game_id, version in list(overdue):
        try:
            if services.advance_phase(game_id=game_id, expected_version=version):
                advanced += 1
        except Exception:
            logger.exception("advance_overdue_games failed for game %s", game_id)
    return advanced


@shared_task
def cleanup_stale_games() -> int:
    now = timezone.now()
    stale_ids = list(Game.objects.filter(Q(phase=Phase.LOBBY, created_at__lt=now-timedelta(hours=2)) | Q(phase=Phase.FINISHED, finished_at__lt=now-timedelta(days=7))).values_list("id", flat=True))
    Game.objects.filter(id__in=stale_ids).delete()
    return len(stale_ids)
