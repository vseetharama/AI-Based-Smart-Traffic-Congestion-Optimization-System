import logging
import queue
import threading
import time
from datetime import datetime, timezone

from database import get_database

logger = logging.getLogger(__name__)


class TrafficLogger:
    """Background traffic logger that writes to MongoDB without blocking the live controller."""

    MAX_WRITE_ATTEMPTS = 3
    RETRY_BACKOFF_SECONDS = 0.1
    DEAD_LETTER_CAPACITY = 256

    def __init__(self, flush_interval_seconds: int = 10):
        self.flush_interval_seconds = flush_interval_seconds
        self._queue = queue.Queue()
        self._shutdown_lock = threading.Lock()
        self._submission_lock = threading.Lock()
        self._failure_lock = threading.Lock()
        self._shutdown_requested = False
        self._stop_token = object()
        self._failed_documents = []
        self._overflow_count = 0
        self._last_error = None
        self._lock = threading.Lock()
        self._last_logged_state = {}
        self._worker_thread = threading.Thread(target=self._run, daemon=True)
        self._worker_thread.start()

    def _run(self):
        while True:
            document = self._queue.get()

            try:
                if document is self._stop_token:
                    return
                self._persist_with_retries(document)
            finally:
                self._queue.task_done()

    def _persist_with_retries(self, document):
        for attempt in range(1, self.MAX_WRITE_ATTEMPTS + 1):
            try:
                self._persist_document(document)
                return True
            except Exception as exc:
                if attempt < self.MAX_WRITE_ATTEMPTS:
                    delay = self.RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
                    logger.warning(
                        "Traffic record write failed (%s); retrying attempt %d/%d",
                        type(exc).__name__,
                        attempt + 1,
                        self.MAX_WRITE_ATTEMPTS,
                    )
                    time.sleep(delay)
                    continue

                with self._failure_lock:
                    self._last_error = type(exc).__name__
                    if len(self._failed_documents) < self.DEAD_LETTER_CAPACITY:
                        self._failed_documents.append(document)
                        failed_count = len(self._failed_documents)
                        overflow_count = self._overflow_count
                        retained = True
                    else:
                        self._overflow_count += 1
                        failed_count = len(self._failed_documents)
                        overflow_count = self._overflow_count
                        retained = False

                if retained:
                    logger.error(
                        "Traffic record write failed after %d attempts (%s); "
                        "retained in dead-letter list (%d/%d)",
                        self.MAX_WRITE_ATTEMPTS,
                        type(exc).__name__,
                        failed_count,
                        self.DEAD_LETTER_CAPACITY,
                    )
                else:
                    logger.error(
                        "Traffic record write failed after %d attempts (%s); "
                        "dead-letter capacity %d exceeded (overflow=%d)",
                        self.MAX_WRITE_ATTEMPTS,
                        type(exc).__name__,
                        self.DEAD_LETTER_CAPACITY,
                        overflow_count,
                    )
                return False
        return False

    def _persist_document(self, document):
        db = get_database()
        collection = db["traffic_logs"]
        collection.insert_one(document)

    @property
    def failure_status(self):
        with self._failure_lock:
            if self._overflow_count:
                status = "overflow"
            elif self._failed_documents:
                status = "degraded"
            else:
                status = "ok"
            return {
                "status": status,
                "dead_letter_count": len(self._failed_documents),
                "overflow_count": self._overflow_count,
                "last_error": self._last_error,
            }

    @property
    def readiness_status(self):
        failure_status = self.failure_status
        if failure_status["status"] != "ok":
            return failure_status["status"]

        with self._submission_lock:
            shutdown_requested = self._shutdown_requested
        if shutdown_requested or not self._worker_thread.is_alive():
            return "not_ready"
        return "ok"

    def log_snapshot(self, road_summaries, current_green_road=None, current_timer=0):
        with self._submission_lock:
            if self._shutdown_requested:
                logger.error("Traffic snapshot rejected after logger shutdown began")
                return
            self._enqueue_snapshots(
                road_summaries,
                current_green_road,
                current_timer,
            )

    def _enqueue_snapshots(self, road_summaries, current_green_road, current_timer):
        if not road_summaries:
            return

        now = datetime.now(timezone.utc)

        for road_id, summary in road_summaries.items():
            road_name = summary.get("road_name") or f"Road {str(road_id).replace('road', '')}"
            tracked_state = {
                "vehicle_count": int(summary.get("vehicle_count", 0) or 0),
                "density_level": (summary.get("density_level") or "LOW").upper(),
                "signal_status": (summary.get("signal_status") or "RED").upper(),
                "recommended_green_time": int(summary.get("recommended_green_time", 0) or 0),
                "waiting_time_status": summary.get("waiting_time_status", "estimated"),
            }

            with self._lock:
                previous_state = self._last_logged_state.get(road_id)
                should_log = False

                if previous_state is None:
                    should_log = True
                else:
                    changed = (
                        previous_state.get("vehicle_count") != tracked_state["vehicle_count"]
                        or previous_state.get("density_level") != tracked_state["density_level"]
                        or previous_state.get("signal_status") != tracked_state["signal_status"]
                        or previous_state.get("recommended_green_time") != tracked_state["recommended_green_time"]
                        or previous_state.get("waiting_time_status") != tracked_state["waiting_time_status"]
                    )
                    if changed:
                        should_log = True
                    else:
                        last_logged_at = previous_state.get("last_logged_at")
                        if last_logged_at is None:
                            should_log = True
                        else:
                            should_log = (now - last_logged_at).total_seconds() >= self.flush_interval_seconds

                if should_log:
                    document = {
                        "timestamp": now,
                        "road_id": str(road_id),
                        "road_name": road_name,
                        "vehicle_count": tracked_state["vehicle_count"],
                        "density_level": tracked_state["density_level"],
                        "signal_status": tracked_state["signal_status"],
                        "remaining_time": int(summary.get("remaining_time", 0) or 0),
                        "waiting_time": (
                            int(summary["waiting_time"])
                            if summary.get("waiting_time") is not None
                            else None
                        ),
                        "waiting_time_status": tracked_state["waiting_time_status"],
                        "recommended_green_time": tracked_state["recommended_green_time"],
                        "prediction": summary.get("prediction", "unknown"),
                        "predicted_vehicle_count": summary.get("predicted_vehicle_count", 0),
                        "prediction_status": summary.get("prediction_status", "failure"),
                        "current_green_road": current_green_road,
                        "current_timer": int(current_timer or 0),
                    }
                    self._queue.put(document)
                    self._last_logged_state[road_id] = {
                        **tracked_state,
                        "last_logged_at": now,
                    }

    def shutdown(self, timeout=5):
        with self._submission_lock:
            with self._shutdown_lock:
                if not self._shutdown_requested:
                    self._shutdown_requested = True
                    self._queue.put(self._stop_token)

        if threading.current_thread() is not self._worker_thread:
            self._worker_thread.join(timeout=max(0, timeout))

        failure_status = self.failure_status
        unfinished_count = self._queue.unfinished_tasks
        if self._worker_thread.is_alive() or failure_status["status"] != "ok":
            logger.error(
                "Traffic logger shutdown incomplete: alive=%s, unfinished=%d, "
                "failure_status=%s",
                self._worker_thread.is_alive(),
                unfinished_count,
                failure_status,
            )
            return False
        return unfinished_count == 0
