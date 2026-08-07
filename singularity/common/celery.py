from functools import wraps
from typing import Optional

from celery import Celery
from celery.signals import worker_ready

from .logger import log as logger

_celery_app: Celery | None = None


def get_celery_app() -> Celery:
    """Get or create the Celery application instance (lazy)."""
    global _celery_app
    if _celery_app is not None:
        return _celery_app

    from singularity.config import get_settings

    s = get_settings()
    logger.info("Initializing Celery application", broker_url=s.celery_broker_url[:50] + "...", backend=s.celery_result_backend[:50] + "...")

    _celery_app = Celery("app", broker=s.celery_broker_url, backend=s.celery_result_backend)
    _celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_time_limit=3600,
        worker_pool="threads" if s.environment == "development" else "prefork",
        worker_concurrency=2,
        worker_prefetch_multiplier=1,
        beat_scheduler="redbeat.RedBeatScheduler",
        redbeat_redis_url=s.celery_broker_url,
        redbeat_key_prefix="celery:beat:",
        broker_connection_retry_on_startup=True,
        beat_schedule={},
    )
    logger.info("Celery application configured successfully")
    return _celery_app


@worker_ready.connect
def init_worker(**kwargs):
    """Initialize worker resources when Celery worker is ready."""
    pass


def task(*args, **kwargs):
    """Task decorator - only supports sync functions now."""

    def decorator(func):
        task_name = func.__name__
        logger.info("Registering Celery task", task_name=task_name, args=args, kwargs=kwargs)

        @get_celery_app().task(*args, **kwargs)
        @wraps(func)
        def wrapper(*task_args, **task_kwargs):
            logger.info("Starting task execution", task_name=task_name, args_count=len(task_args), kwargs_keys=list(task_kwargs.keys()))

            try:
                result = func(*task_args, **task_kwargs)
                logger.info("Task completed successfully", task_name=task_name)
                return result
            except Exception as e:
                logger.error("Task execution failed", task_name=task_name, error=str(e), error_type=type(e).__name__)
                raise

        logger.info("Task registered successfully", task_name=task_name)
        return wrapper

    return decorator


def submit_task(task_name: str, *args, countdown: Optional[int] = None, **kwargs):
    """Submit a task."""
    logger.info("Submitting task to queue", task_name=task_name, args_count=len(args), kwargs_keys=list(kwargs.keys()), countdown=countdown)

    try:
        result = get_celery_app().send_task(task_name, args=args, kwargs=kwargs, countdown=countdown)
        logger.info("Task submitted successfully", task_name=task_name, task_id=result.id if hasattr(result, "id") else "unknown")
        return result
    except Exception as e:
        logger.error("Failed to submit task", task_name=task_name, error=str(e), error_type=type(e).__name__)
        raise


# Backward compat
celery_app = None  # Consumers should use get_celery_app() instead
