from flask import Flask, request, jsonify, Response
from flask_cors import CORS
import base64
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import urlsplit
from werkzeug.utils import secure_filename
from shared_state import (
    controller_state,
    controller_state_lock,
    road_results,
    road_results_lock,
)
from worker import Worker
from traffic_controller import TrafficController
from database import close_connection, get_database, get_database_name
from prediction.predictor import MODEL_PATH, SCALER_PATH
from analytics import get_history, get_today_summary, get_weekly_summary, get_monthly_summary
from analytics import format_timestamp_for_display
from reports import build_pdf_report, build_csv_report

logger = logging.getLogger(__name__)
ROAD_IDS = ("road1", "road2", "road3", "road4")
PRODUCER_SHUTDOWN_TIMEOUT_SECONDS = 20
LOGGER_SHUTDOWN_TIMEOUT_SECONDS = 5

# Initialize Flask app
app = Flask(__name__)


LOCAL_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def _cors_origins_from_environment(environ=None):
    environment = os.environ if environ is None else environ
    configured_origins = environment.get("CORS_ALLOWED_ORIGINS")
    if configured_origins is None:
        return list(LOCAL_CORS_ORIGINS)

    origins = []
    for configured_origin in configured_origins.split(","):
        origin = configured_origin.strip().rstrip("/")
        if not origin:
            continue
        parsed_origin = urlsplit(origin)
        if (
            "*" in origin
            or parsed_origin.scheme not in {"http", "https"}
            or not parsed_origin.netloc
            or parsed_origin.path
            or parsed_origin.query
            or parsed_origin.fragment
            or parsed_origin.username is not None
            or parsed_origin.password is not None
        ):
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must contain exact http(s) origins without paths or wildcards."
            )
        try:
            parsed_origin.port
        except ValueError as exc:
            raise ValueError("CORS_ALLOWED_ORIGINS contains an invalid port.") from exc
        origins.append(origin)

    return list(dict.fromkeys(origins))


def _configure_cors(flask_app, environ=None):
    allowed_origins = _cors_origins_from_environment(environ)
    CORS(flask_app, origins=allowed_origins)
    flask_app.config["CORS_ALLOWED_ORIGINS"] = allowed_origins
    return allowed_origins


CORS_ALLOWED_ORIGINS = _configure_cors(app)

# Configure upload folder
UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

SUPPORTED_VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".avi", ".mkv", ".webm"})
DEFAULT_MAX_UPLOAD_SIZE_MB = 512


def _max_upload_size_bytes(environ=None):
    environment = os.environ if environ is None else environ
    configured_size = environment.get("MAX_UPLOAD_SIZE_MB")
    if configured_size is None:
        size_mb = DEFAULT_MAX_UPLOAD_SIZE_MB
    else:
        try:
            size_mb = int(configured_size)
        except ValueError as exc:
            raise ValueError("MAX_UPLOAD_SIZE_MB must be a positive integer.") from exc
    if size_mb <= 0:
        raise ValueError("MAX_UPLOAD_SIZE_MB must be a positive integer.")
    return size_mb * 1024 * 1024


app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = _max_upload_size_bytes()
DETECTION_FRESHNESS_SECONDS = 10

# Background services are created only by the explicit startup lifecycle.
workers = {}
worker_threads = []
controller = None
controller_thread = None


def _worker_thread_main(worker, stop_event):
    while not stop_event.is_set():
        if worker.video_source and os.path.exists(worker.video_source):
            worker.process_loop()
        else:
            stop_event.wait(1)


class BackgroundServiceManager:
    """Owns the process-local video workers, controller, and their threads."""

    _instance = None
    _instance_lock = Lock()

    def __new__(cls):
        with cls._instance_lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._lock = Lock()
                instance._stop_event = Event()
                instance._state = "stopped"
                instance._startup_error = None
                instance.workers = workers
                instance.worker_threads = worker_threads
                instance.controller = None
                instance.controller_thread = None
                cls._instance = instance
            return cls._instance

    def __init__(self):
        pass

    def start(self):
        global controller, controller_thread

        with self._lock:
            if self._state == "running":
                return True
            if self._state != "stopped":
                return False

            self._state = "starting"
            self._startup_error = None
            stop_event = Event()
            self._stop_event = stop_event
            new_workers = {}
            new_worker_threads = []
            new_controller = None
            new_controller_thread = None

            try:
                for road_id in ROAD_IDS:
                    new_workers[road_id] = Worker(road_id, "")

                new_controller = TrafficController()

                for road_id, worker in new_workers.items():
                    thread = Thread(
                        target=_worker_thread_main,
                        args=(worker, stop_event),
                        daemon=True,
                        name=f"traffic-worker-{road_id}",
                    )
                    new_worker_threads.append(thread)
                    thread.start()

                new_controller_thread = Thread(
                    target=new_controller.start,
                    daemon=True,
                    name="traffic-controller",
                )
                new_controller_thread.start()
            except Exception as exc:
                self._state = "failed"
                self._startup_error = type(exc).__name__
                self.workers.clear()
                self.workers.update(new_workers)
                self.worker_threads.clear()
                self.worker_threads.extend(new_worker_threads)
                self.controller = new_controller
                self.controller_thread = new_controller_thread
                controller = new_controller
                controller_thread = new_controller_thread
                stop_event.set()
                self._stop_components(
                    new_workers,
                    new_worker_threads,
                    new_controller,
                    new_controller_thread,
                )
                logger.error(
                    "Background-service startup failed (%s)",
                    self._startup_error,
                )
                return False

            self.workers.clear()
            self.workers.update(new_workers)
            self.worker_threads.clear()
            self.worker_threads.extend(new_worker_threads)
            self.controller = new_controller
            self.controller_thread = new_controller_thread
            controller = new_controller
            controller_thread = new_controller_thread
            self._state = "running"
            return True

    def _stop_components(
        self,
        active_workers,
        active_worker_threads,
        active_controller,
        active_controller_thread,
    ):
        for worker in active_workers.values():
            try:
                worker.stop()
            except Exception as exc:
                logger.error("Traffic worker shutdown failed (%s)", type(exc).__name__)

        logger_stopped = True
        if active_controller is not None:
            try:
                active_controller.stop()
            except Exception as exc:
                logger.error(
                    "Traffic controller shutdown failed (%s)",
                    type(exc).__name__,
                )

        threads = list(active_worker_threads)
        if active_controller_thread is not None:
            threads.append(active_controller_thread)

        producer_deadline = (
            time.monotonic() + PRODUCER_SHUTDOWN_TIMEOUT_SECONDS
        )
        for thread in threads:
            try:
                if thread.is_alive():
                    remaining = max(0, producer_deadline - time.monotonic())
                    thread.join(timeout=remaining)
            except RuntimeError:
                # A thread that failed to start cannot be joined.
                continue

        remaining_producers = [
            thread.name for thread in threads if thread.is_alive()
        ]
        if remaining_producers:
            logger.error(
                "Traffic producers did not stop before the shutdown deadline: %s; "
                "logger shutdown deferred to avoid losing queued records",
                ", ".join(remaining_producers),
            )
            return remaining_producers

        if active_controller is not None:
            try:
                logger_stopped = active_controller.close(
                    timeout=LOGGER_SHUTDOWN_TIMEOUT_SECONDS
                )
            except Exception as exc:
                logger.error(
                    "Traffic logger shutdown failed (%s)",
                    type(exc).__name__,
                )
                return ["traffic-logger"]

        if not logger_stopped:
            return ["traffic-logger"]
        return []

    def stop(self):
        global controller, controller_thread

        with self._lock:
            if self._state == "stopped":
                return True

            self._state = "stopping"
            self._stop_event.set()
            active_workers = dict(self.workers)
            active_worker_threads = list(self.worker_threads)
            active_controller = self.controller
            active_controller_thread = self.controller_thread

            remaining_components = self._stop_components(
                active_workers,
                active_worker_threads,
                active_controller,
                active_controller_thread,
            )
            if remaining_components:
                self._state = "failed"
                self._startup_error = "BackgroundThreadDidNotStop"
                logger.error(
                    "Background-service shutdown incomplete: %s",
                    ", ".join(remaining_components),
                )
                return False

            self.workers.clear()
            self.worker_threads.clear()
            self.controller = None
            self.controller_thread = None
            controller = None
            controller_thread = None
            self._state = "stopped"
            self._startup_error = None
            return True

    def readiness(self):
        with self._lock:
            is_running = self._state == "running"
            active_workers = dict(self.workers)
            active_worker_threads = list(self.worker_threads)
            active_controller = self.controller
            active_controller_thread = self.controller_thread
            startup_error = self._startup_error

        workers_ready = (
            is_running
            and len(active_workers) == len(ROAD_IDS)
            and len(active_worker_threads) == len(ROAD_IDS)
            and all(thread.is_alive() for thread in active_worker_threads)
        )
        yolo_ready = workers_ready and all(
            worker.model is not None for worker in active_workers.values()
        )
        controller_ready = (
            is_running
            and active_controller_thread is not None
            and active_controller_thread.is_alive()
        )
        logger_failure_status = {
            "dead_letter_count": 0,
            "overflow_count": 0,
        }
        if active_controller is not None:
            logger_failure_status = active_controller.logger_failure_status
            raw_logger_status = active_controller.logger_readiness_status
        else:
            raw_logger_status = "not_ready"
        if raw_logger_status == "ok" and is_running:
            logger_status = "ready"
        elif raw_logger_status in ("degraded", "overflow"):
            logger_status = raw_logger_status
        else:
            logger_status = "not_ready"

        return {
            "background_services": "ready" if is_running else "not_ready",
            "workers": "ready" if workers_ready else "not_ready",
            "traffic_controller": "ready" if controller_ready else "not_ready",
            "yolo_model": "ready" if yolo_ready else "not_ready",
            "traffic_logger": logger_status,
            "traffic_logger_dead_letter_count": logger_failure_status[
                "dead_letter_count"
            ],
            "traffic_logger_overflow_count": logger_failure_status[
                "overflow_count"
            ],
            "startup_error": startup_error,
        }


background_services = BackgroundServiceManager()


def initialize_threads():
    return background_services.start()


def start_background_threads():
    return initialize_threads()


def stop_background_threads():
    if background_services.stop():
        try:
            close_connection()
        except Exception as exc:
            logger.error("MongoDB shutdown failed (%s)", type(exc).__name__)


def run_development_server(debug_mode, port):
    try:
        app.run(debug=debug_mode, host="0.0.0.0", port=port)
    finally:
        stop_background_threads()


def initialize_mongodb():
    """Probe MongoDB without making database availability a process requirement."""
    try:
        get_database()
        logger.info("MongoDB initialization complete for database %s", get_database_name())
        return True
    except Exception as exc:
        logger.warning("MongoDB initialization failed (%s)", type(exc).__name__)
        return False


@app.route("/upload", methods=["POST"])
def upload_files():
    """
    Handle file uploads from the frontend.
    Expects up to 4 files: road1, road2, road3, road4
    """
    try:
        pending_uploads = []

        for road in ["road1", "road2", "road3", "road4"]:
            if road in request.files:
                file = request.files[road]
                if file and file.filename:
                    try:
                        extension = _validated_video_extension(file.filename)
                    except ValueError as exc:
                        return jsonify({"message": str(exc)}), 400
                    pending_uploads.append((road, file, extension))

        if not pending_uploads:
            return jsonify({"message": "No files received"}), 400

        uploaded_files = {}
        for road, file, extension in pending_uploads:
            filepath = _save_uploaded_file(file, extension)
            uploaded_files[road] = filepath
            if road in workers:
                workers[road].video_source = filepath

        return jsonify({
            "message": "Files uploaded successfully",
            "files": uploaded_files,
        }), 200
    except Exception:
        logger.exception("Upload failed")
        return jsonify({"message": "Upload failed"}), 500


def _validated_video_extension(filename):
    safe_filename = secure_filename(filename or "")
    extension = Path(safe_filename).suffix.lower()
    if not safe_filename or extension not in SUPPORTED_VIDEO_EXTENSIONS:
        supported_extensions = ", ".join(sorted(SUPPORTED_VIDEO_EXTENSIONS))
        raise ValueError(f"Unsupported video format. Allowed extensions: {supported_extensions}.")
    return extension


def _save_uploaded_file(file, extension):
    file_descriptor, filepath = tempfile.mkstemp(
        prefix="traffic-upload-",
        suffix=extension,
        dir=app.config["UPLOAD_FOLDER"],
    )
    try:
        with os.fdopen(file_descriptor, "wb") as destination:
            file.save(destination)
    except Exception:
        try:
            os.unlink(filepath)
        except FileNotFoundError:
            pass
        raise
    return filepath


@app.route("/dashboard", methods=["GET"])
def dashboard():
    with road_results_lock:
        latest_road_results = {
            road_id: data.copy()
            for road_id, data in road_results.items()
        }

    now = datetime.now(timezone.utc)
    with controller_state_lock:
        road_summaries = {}
        for road_id, summary in controller_state.get("road_summaries", {}).items():
            enriched_summary = summary.copy()
            latest_data = latest_road_results.get(road_id, {})
            for field in ("vehicle_count", "density_score", "density_level", "recommended_green_time", "last_updated"):
                if field in latest_data:
                    enriched_summary[field] = latest_data[field]

            last_detection = latest_data.get("last_updated")
            if last_detection is None:
                detection_age_seconds = None
                detection_status = "no_data"
            else:
                if last_detection.tzinfo is None:
                    last_detection = last_detection.replace(tzinfo=timezone.utc)
                detection_age_seconds = max(0.0, (now - last_detection).total_seconds())
                detection_status = (
                    "fresh"
                    if detection_age_seconds <= DETECTION_FRESHNESS_SECONDS
                    else "stale"
                )

            enriched_summary["detection_status"] = detection_status
            enriched_summary["detection_age_seconds"] = (
                round(detection_age_seconds, 1)
                if detection_age_seconds is not None
                else None
            )
            enriched_summary["predicted_vehicle_count"] = latest_data.get("predicted_vehicle_count", 0)
            enriched_summary["prediction_status"] = latest_data.get("prediction_status", "failure")
            road_summaries[road_id] = enriched_summary

        response = {
            "current_green_road": controller_state.get("current_green_road"),
            "current_timer": controller_state.get("current_timer"),
            "signal_phase": controller_state.get("signal_phase", "WAITING"),
            "transition_timer": controller_state.get("transition_timer", 0),
            "road_summaries": road_summaries,
            "timestamp": controller_state.get("timestamp"),
            "system_status": controller_state.get("system_status", "WAITING_FOR_VIDEO"),
        }
    return jsonify(response), 200


@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint"""
    return jsonify({"status": "Backend is running"}), 200


@app.route("/health/ready", methods=["GET"])
def readiness():
    """Report dependency readiness separately from the process liveness check."""
    components = background_services.readiness()

    try:
        get_database().command("ping")
        components["database"] = "ready"
    except Exception as exc:
        logger.warning("Readiness check found MongoDB unavailable (%s)", type(exc).__name__)
        components["database"] = "not_ready"

    components["lstm_prediction"] = (
        "configured"
        if MODEL_PATH.is_file() and SCALER_PATH.is_file()
        else "optional_fallback"
    )
    required_components = (
        "background_services",
        "workers",
        "traffic_controller",
        "yolo_model",
        "traffic_logger",
        "database",
    )
    is_ready = all(components[name] == "ready" for name in required_components)
    return jsonify({
        "status": "ready" if is_ready else "not_ready",
        "components": components,
    }), (200 if is_ready else 503)


@app.route("/analytics/history", methods=["GET"])
def analytics_history():
    try:
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        records = get_history(start_date=start_date, end_date=end_date)
        if not records:
            return jsonify({"status": "error", "message": "No analytics records found"}), 404
        # Convert timestamps to Asia/Kolkata formatted strings for consistent frontend display
        formatted = []
        for r in records:
            rec = r.copy()
            if "_id" in rec:
                rec["_id"] = str(rec["_id"])
            rec_timestamp = rec.get("timestamp")
            rec["timestamp"] = format_timestamp_for_display(rec_timestamp) if rec_timestamp else None
            formatted.append(rec)
        return jsonify({"status": "success", "records": formatted}), 200
    except Exception as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500


@app.route("/analytics/today", methods=["GET"])
def analytics_today():
    try:
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        result = get_today_summary(start_date=start_date, end_date=end_date)
        if not result:
            return jsonify({"status": "error", "message": "No analytics records found"}), 404
        return jsonify(result), 200
    except Exception as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500


@app.route("/analytics/weekly", methods=["GET"])
def analytics_weekly():
    try:
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        result = get_weekly_summary(start_date=start_date, end_date=end_date)
        if not result:
            return jsonify({"status": "error", "message": "No analytics records found"}), 404
        return jsonify(result), 200
    except Exception as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500


@app.route("/analytics/monthly", methods=["GET"])
def analytics_monthly():
    try:
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        result = get_monthly_summary(start_date=start_date, end_date=end_date)
        if not result:
            return jsonify({"status": "error", "message": "No analytics records found"}), 404
        return jsonify(result), 200
    except Exception as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500


@app.route("/reports/pdf", methods=["GET"])
def export_pdf_report():
    try:
        range_name = request.args.get("range", "today")
        pdf_content = build_pdf_report(range_name)
        pdf_bytes = base64.b64decode(pdf_content)
        headers = {
            "Content-Disposition": f"attachment; filename=traffic-report-{range_name}.pdf"
        }
        return Response(pdf_bytes, mimetype="application/pdf", headers=headers), 200
    except Exception as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500


@app.route("/reports/csv", methods=["GET"])
def export_csv_report():
    try:
        range_name = request.args.get("range", "today")
        csv_content = build_csv_report(range_name)
        headers = {
            "Content-Disposition": f"attachment; filename=traffic-report-{range_name}.csv"
        }
        return Response(csv_content, mimetype="text/csv", headers=headers), 200
    except Exception as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "false").strip().lower() in ("1", "true", "yes")
    if not debug_mode or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        initialize_mongodb()
        start_background_threads()
    port = int(os.environ.get("PORT", "5000"))
    logger.info("Starting Flask development server on port %s", port)
    run_development_server(debug_mode, port)
