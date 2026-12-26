from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "mother_baby_video_studio",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.content_tasks", "app.workers.asset_tasks", "app.workers.render_tasks"],
)

celery_app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "content.run_job": {"queue": "ai"}, "assets.run_job": {"queue": "ai"},
        "video.render_job": {"queue": "render"},         "video.reap_stale": {"queue": "default"},
    },
    beat_schedule={"reap-stale-renders": {"task": "video.reap_stale", "schedule": 60.0}},
)


@celery_app.task(name="worker.health.ping")  # type: ignore[misc]
def health_ping() -> str:
    return "pong"
