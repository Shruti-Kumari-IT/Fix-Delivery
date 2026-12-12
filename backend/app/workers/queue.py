"""Background job dispatch: in-process thread pool (default) or Celery + Redis (TASK_BACKEND=celery)."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from ..config import get_settings

settings = get_settings()
log = logging.getLogger("fixdelivery.queue")
_executor: ThreadPoolExecutor | None = None


def _pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=settings.worker_threads, thread_name_prefix="fd-worker")
    return _executor


def enqueue_job(job_id: str) -> str:
    if settings.task_backend == "celery":
        from .celery_app import run_job_task

        run_job_task.delay(job_id)
        return "celery"
    from ..services.pipeline import run_job

    _pool().submit(run_job, job_id)
    return "thread"


def shutdown() -> None:
    if _executor:
        _executor.shutdown(wait=False, cancel_futures=True)
