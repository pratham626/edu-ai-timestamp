from app.core.config import get_settings

settings = get_settings()

try:
    from celery import Celery

    celery_app = Celery(
        "edustamp_ai",
        broker=settings.CELERY_BROKER_URL,
        backend=settings.CELERY_RESULT_BACKEND,
        include=["app.workers.tasks"],
    )
    celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        task_track_started=True,
    )
except ImportError:
    class _NoopCelery:
        def task(self, *args, **kwargs):
            def decorator(fn):
                fn.delay = lambda *a, **kw: None
                return fn
            return decorator

    celery_app = _NoopCelery()
