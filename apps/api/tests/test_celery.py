from app.workers.celery_app import health_ping


def test_health_task_runs_locally() -> None:
    assert health_ping.run() == "pong"
