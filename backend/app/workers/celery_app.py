"""Celery worker entry point (used when TASK_BACKEND=celery).

Run:  celery -A app.workers.celery_app worker --loglevel=info --concurrency=2
Beat: celery -A app.workers.celery_app beat   (drives nightly patch checks and twin reaping)
"""
from __future__ import annotations

from celery import Celery

from ..config import get_settings

settings = get_settings()
celery = Celery("fixdelivery", broker=settings.redis_url, backend=settings.redis_url)
celery.conf.update(task_acks_late=True, worker_prefetch_multiplier=1, task_time_limit=1800,
                   beat_schedule={"scheduler-tick": {"task": "fixdelivery.scheduler_tick", "schedule": 60.0}})


@celery.task(name="fixdelivery.run_job")
def run_job_task(job_id: str) -> None:
    from ..services.pipeline import run_job

    run_job(job_id)


@celery.task(name="fixdelivery.scheduler_tick")
def scheduler_tick_task() -> None:
    from .scheduler import tick

    tick()
