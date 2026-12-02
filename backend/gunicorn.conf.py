"""Gunicorn settings and worker-local background-service lifecycle hooks."""

import atexit
import os


bind = f"0.0.0.0:{int(os.environ.get('PORT', '10000'))}"
workers = 1
threads = 4
preload_app = False
graceful_timeout = 60


def post_worker_init(worker):
    from app import (
        initialize_mongodb,
        start_background_threads,
        stop_background_threads,
    )

    atexit.register(stop_background_threads)
    if not initialize_mongodb():
        worker.log.warning("MongoDB is unavailable; database-backed APIs may be degraded")
    if not start_background_threads():
        worker.log.error("Background services did not start; readiness will fail")


def worker_int(worker):
    from app import stop_background_threads

    stop_background_threads()
