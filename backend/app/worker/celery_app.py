from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "auto_clipper",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.worker.tasks", "app.worker.cleanup_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_routes={
        "app.worker.tasks.run_stage1_analysis": {"queue": "ai_analysis"},
        "app.worker.tasks.run_stage2_final_render": {"queue": "gpu_render"},
        "app.worker.cleanup_tasks.cleanup_expired_temp_storage": {"queue": "maintenance"},
    },
    beat_schedule={
        "cleanup-temp-storage-every-6h": {
            "task": "app.worker.cleanup_tasks.cleanup_expired_temp_storage",
            "schedule": crontab(minute=0, hour="*/6"),
        }
    },
)

