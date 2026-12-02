import importlib
import os
import runpy
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as flask_app
import database
import traffic_logger
import wsgi

LIFECYCLE_EVENTS = []
RealThread = threading.Thread


class FakeWorker:
    instances = []
    events = []

    def __init__(self, road_id, video_source):
        self.road_id = road_id
        self.video_source = video_source
        self.model = object()
        self.stopped = False
        self.instances.append(self)

    def stop(self):
        self.stopped = True
        LIFECYCLE_EVENTS.append(("worker_stopped", self.road_id))


class FakeController:
    instances = []
    events = []

    def __init__(self):
        self.stopped = False
        self.close_calls = 0
        self.instances.append(self)

    def start(self):
        pass

    def stop(self):
        self.stopped = True
        LIFECYCLE_EVENTS.append(("controller_stopped", None))

    def close(self, timeout=5):
        self.close_calls += 1
        LIFECYCLE_EVENTS.append(("controller_closed", None))
        return True

    @property
    def logger_failure_status(self):
        return {
            "status": "ok",
            "dead_letter_count": 0,
            "overflow_count": 0,
        }

    @property
    def logger_readiness_status(self):
        return "ok"


class FakeThread:
    instances = []
    fail_start_names = set()
    stuck_names = set()

    def __init__(self, target, args=(), daemon=None, name=None):
        self.target = target
        self.args = args
        self.daemon = daemon
        self.name = name
        self.started = False
        self._alive = False
        self._target_run = False
        self.instances.append(self)

    def start(self):
        if self.name in self.fail_start_names:
            raise RuntimeError("simulated thread start failure")
        self.started = True
        self._alive = True
        LIFECYCLE_EVENTS.append(("thread_started", self.name))

    def is_alive(self):
        return self._alive

    def join(self, timeout=None):
        if self.name in self.stuck_names or not self._alive:
            return
        if not self._target_run:
            self.target(*self.args)
            self._target_run = True
        self._alive = False
        LIFECYCLE_EVENTS.append(("thread_joined", self.name))


class SynchronousThread:
    """Runs the logger target during join so tests create no real thread."""

    def __init__(self, target, daemon=None):
        self.target = target
        self.started = False
        self._alive = False
        self._target_run = False

    def start(self):
        self.started = True
        self._alive = True

    def is_alive(self):
        return self._alive

    def join(self, timeout=None):
        if self._alive and not self._target_run:
            self.target()
            self._target_run = True
            self._alive = False


class PausedThread(SynchronousThread):
    def __init__(self, target, daemon=None):
        super().__init__(target, daemon)
        self.allow_join = False

    def join(self, timeout=None):
        if self.allow_join:
            super().join(timeout)


class RuntimeLifecycleTests(unittest.TestCase):
    def setUp(self):
        FakeThread.stuck_names.clear()
        FakeThread.fail_start_names.clear()
        self.manager = flask_app.background_services
        self.manager.stop()
        flask_app.workers.clear()
        flask_app.worker_threads.clear()
        FakeWorker.instances = []
        FakeWorker.events = []
        FakeController.instances = []
        FakeController.events = []
        FakeThread.instances = []
        LIFECYCLE_EVENTS.clear()

    def tearDown(self):
        FakeThread.stuck_names.clear()
        self.manager.stop()
        flask_app.workers.clear()
        flask_app.worker_threads.clear()

    def _service_patches(self):
        return (
            patch("app.Worker", FakeWorker),
            patch("app.TrafficController", FakeController),
            patch("app.Thread", FakeThread),
        )

    def test_manager_start_is_idempotent_and_shutdown_is_complete(self):
        with self._service_patches()[0] as worker_patch:
            with self._service_patches()[1] as controller_patch:
                with self._service_patches()[2] as thread_patch:
                    self.assertTrue(self.manager.start())
                    self.assertTrue(self.manager.start())
                    self.assertEqual(len(FakeWorker.instances), len(flask_app.ROAD_IDS))
                    self.assertEqual(len(FakeController.instances), 1)
                    self.assertTrue(self.manager.stop())
                    self.assertTrue(self.manager.stop())

        self.assertIsNotNone(worker_patch)
        self.assertIsNotNone(controller_patch)
        self.assertIsNotNone(thread_patch)
        self.assertEqual(FakeController.instances[0].close_calls, 1)

    def test_partial_startup_failure_stops_started_threads_before_logger(self):
        FakeThread.fail_start_names.add("traffic-worker-road2")

        with self._service_patches()[0]:
            with self._service_patches()[1]:
                with self._service_patches()[2]:
                    self.assertFalse(self.manager.start())

        self.assertTrue(all(worker.stopped for worker in FakeWorker.instances))
        self.assertTrue(FakeController.instances[0].stopped)
        self.assertEqual(FakeController.instances[0].close_calls, 1)
        join_index = LIFECYCLE_EVENTS.index(
            ("thread_joined", "traffic-worker-road1")
        )
        close_index = LIFECYCLE_EVENTS.index(("controller_closed", None))
        self.assertLess(join_index, close_index)
        self.assertEqual(self.manager.readiness()["background_services"], "not_ready")

    def test_separately_constructed_managers_share_one_process_manager(self):
        second_manager = flask_app.BackgroundServiceManager()
        self.assertIs(second_manager, self.manager)

        with self._service_patches()[0]:
            with self._service_patches()[1]:
                with self._service_patches()[2]:
                    self.assertTrue(self.manager.start())
                    self.assertTrue(second_manager.start())
                    self.assertEqual(len(FakeController.instances), 1)
                    self.assertTrue(self.manager.stop())

    def test_producer_timeout_defers_logger_until_producer_exits(self):
        for stuck_name in ("traffic-worker-road1", "traffic-controller"):
            with self.subTest(thread=stuck_name):
                FakeThread.stuck_names.add(stuck_name)
                with self._service_patches()[0]:
                    with self._service_patches()[1]:
                        with self._service_patches()[2]:
                            self.assertTrue(self.manager.start())
                            controller = FakeController.instances[-1]
                            self.assertFalse(self.manager.stop())
                            self.assertEqual(controller.close_calls, 0)

                            FakeThread.stuck_names.remove(stuck_name)
                            self.assertTrue(self.manager.stop())
                            self.assertEqual(controller.close_calls, 1)

    def test_logger_shutdown_drains_queued_records(self):
        collection = MagicMock()
        database_mock = {"traffic_logs": collection}

        with patch("traffic_logger.threading.Thread", SynchronousThread):
            with patch("traffic_logger.get_database", return_value=database_mock):
                logger = traffic_logger.TrafficLogger()
                logger.log_snapshot({
                    "road1": {
                        "vehicle_count": 3,
                        "density_level": "LOW",
                        "signal_status": "RED",
                    },
                })

                self.assertTrue(logger.shutdown(timeout=1))

        collection.insert_one.assert_called_once()
        self.assertEqual(logger._queue.unfinished_tasks, 0)
        self.assertEqual(logger._failed_documents, [])

    def test_logger_thread_timeout_preserves_queue_for_retry(self):
        with patch("traffic_logger.threading.Thread", PausedThread):
            logger = traffic_logger.TrafficLogger()
            logger._persist_document = MagicMock()
            logger.log_snapshot({
                "road1": {
                    "vehicle_count": 3,
                    "density_level": "LOW",
                    "signal_status": "RED",
                },
            })

            with self.assertLogs("traffic_logger", level="ERROR"):
                self.assertFalse(logger.shutdown(timeout=0))

            self.assertTrue(logger._worker_thread.is_alive())
            self.assertEqual(logger._queue.unfinished_tasks, 2)

            logger._worker_thread.allow_join = True
            self.assertTrue(logger.shutdown(timeout=1))

        self.assertEqual(logger._queue.unfinished_tasks, 0)

    def test_producer_enqueuing_during_shutdown_is_ordered_before_sentinel(self):
        collection = MagicMock()
        database_mock = {"traffic_logs": collection}
        producer_inside_enqueue = threading.Event()
        release_producer = threading.Event()
        shutdown_started = threading.Event()
        shutdown_results = []
        producer_errors = []

        with patch("traffic_logger.threading.Thread", SynchronousThread):
            with patch("traffic_logger.get_database", return_value=database_mock):
                logger = traffic_logger.TrafficLogger()
                original_enqueue = logger._enqueue_snapshots

                def blocked_enqueue(*args):
                    producer_inside_enqueue.set()
                    if not release_producer.wait(timeout=2):
                        raise TimeoutError("producer release was not signalled")
                    return original_enqueue(*args)

                logger._enqueue_snapshots = blocked_enqueue

                def enqueue_from_producer():
                    try:
                        logger.log_snapshot({
                            "road1": {
                                "vehicle_count": 3,
                                "density_level": "LOW",
                                "signal_status": "RED",
                            },
                        })
                    except Exception as exc:
                        producer_errors.append(exc)

                def shutdown_logger():
                    shutdown_started.set()
                    shutdown_results.append(logger.shutdown(timeout=1))

                producer = RealThread(target=enqueue_from_producer)
                producer.start()
                self.assertTrue(producer_inside_enqueue.wait(timeout=2))

                shutdown = RealThread(target=shutdown_logger)
                shutdown.start()
                self.assertTrue(shutdown_started.wait(timeout=2))
                release_producer.set()

                producer.join(timeout=3)
                shutdown.join(timeout=3)

        self.assertFalse(producer.is_alive())
        self.assertFalse(shutdown.is_alive())
        self.assertEqual(producer_errors, [])
        self.assertEqual(shutdown_results, [True])
        collection.insert_one.assert_called_once()

    def test_failed_writes_retry_before_becoming_dead_letters(self):
        with patch("traffic_logger.threading.Thread", SynchronousThread):
            logger = traffic_logger.TrafficLogger()
            logger._persist_document = MagicMock(
                side_effect=[
                    RuntimeError("temporary failure"),
                    RuntimeError("temporary failure"),
                    None,
                ]
            )
            logger.log_snapshot({
                "road1": {
                    "vehicle_count": 3,
                    "density_level": "LOW",
                    "signal_status": "RED",
                },
            })

            with patch("traffic_logger.time.sleep"):
                self.assertTrue(logger.shutdown(timeout=1))

        self.assertEqual(logger._persist_document.call_count, 3)
        self.assertEqual(logger.failure_status["status"], "ok")
        self.assertEqual(logger._failed_documents, [])

    def test_logger_retains_failed_record_and_reports_incomplete_shutdown(self):
        collection = MagicMock()
        collection.insert_one.side_effect = RuntimeError("simulated database failure")
        database_mock = {"traffic_logs": collection}

        with patch("traffic_logger.threading.Thread", SynchronousThread):
            with patch("traffic_logger.get_database", return_value=database_mock):
                logger = traffic_logger.TrafficLogger()
                logger.log_snapshot({
                    "road1": {
                        "vehicle_count": 3,
                        "density_level": "LOW",
                        "signal_status": "RED",
                    },
                })

                with self.assertLogs("traffic_logger", level="ERROR"):
                    with patch("traffic_logger.time.sleep"):
                        self.assertFalse(logger.shutdown(timeout=1))

        self.assertEqual(len(logger._failed_documents), 1)
        self.assertEqual(logger._queue.unfinished_tasks, 0)
        self.assertEqual(logger.failure_status["status"], "degraded")

    def test_dead_letter_capacity_reports_overflow(self):
        with patch("traffic_logger.threading.Thread", SynchronousThread):
            with patch.object(traffic_logger.TrafficLogger, "MAX_WRITE_ATTEMPTS", 1):
                with patch.object(traffic_logger.TrafficLogger, "DEAD_LETTER_CAPACITY", 1):
                    logger = traffic_logger.TrafficLogger()
                    logger._persist_document = MagicMock(
                        side_effect=RuntimeError("permanent failure")
                    )
                    logger.log_snapshot({
                        road_id: {
                            "vehicle_count": index,
                            "density_level": "LOW",
                            "signal_status": "RED",
                        }
                        for index, road_id in enumerate(
                            ("road1", "road2", "road3"),
                            start=1,
                        )
                    })

                    with self.assertLogs("traffic_logger", level="ERROR"):
                        self.assertFalse(logger.shutdown(timeout=1))

        self.assertEqual(len(logger._failed_documents), 1)
        self.assertEqual(logger.failure_status["status"], "overflow")
        self.assertEqual(logger.failure_status["overflow_count"], 2)

    def test_health_contract_is_preserved(self):
        response = flask_app.app.test_client().get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "Backend is running"})

    def test_readiness_reports_database_failure_without_affecting_liveness(self):
        not_ready = {
            "background_services": "ready",
            "workers": "ready",
            "traffic_controller": "ready",
            "yolo_model": "ready",
            "traffic_logger": "ready",
            "traffic_logger_dead_letter_count": 0,
            "traffic_logger_overflow_count": 0,
            "startup_error": None,
        }
        client = flask_app.app.test_client()

        with patch.object(
            flask_app.background_services,
            "readiness",
            return_value=not_ready,
        ):
            with patch("app.get_database", side_effect=RuntimeError("unavailable")):
                response = client.get("/health/ready")
                liveness_response = client.get("/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["components"]["database"], "not_ready")
        self.assertEqual(liveness_response.status_code, 200)

    def test_readiness_exposes_healthy_degraded_and_overflow_logger_states(self):
        manager = flask_app.background_services
        worker_instances = {
            road_id: SimpleNamespace(model=object())
            for road_id in flask_app.ROAD_IDS
        }
        alive_threads = [
            SimpleNamespace(is_alive=lambda: True)
            for _ in flask_app.ROAD_IDS
        ]
        controller_thread = SimpleNamespace(is_alive=lambda: True)
        database_mock = MagicMock()
        cases = (
            ("ok", 0, 0, "ready", 200),
            ("degraded", 2, 0, "degraded", 503),
            ("overflow", 256, 3, "overflow", 503),
        )

        for raw_status, dead_letters, overflows, expected_status, expected_code in cases:
            with self.subTest(logger_status=raw_status):
                controller = SimpleNamespace(
                    logger_readiness_status=raw_status,
                    logger_failure_status={
                        "status": raw_status,
                        "dead_letter_count": dead_letters,
                        "overflow_count": overflows,
                    }
                )
                with patch.object(manager, "_state", "running"):
                    with patch.object(manager, "workers", worker_instances):
                        with patch.object(manager, "worker_threads", alive_threads):
                            with patch.object(manager, "controller", controller):
                                with patch.object(
                                    manager,
                                    "controller_thread",
                                    controller_thread,
                                ):
                                    with patch(
                                        "app.get_database",
                                        return_value=database_mock,
                                    ):
                                        response = flask_app.app.test_client().get(
                                            "/health/ready"
                                        )

                payload = response.get_json()
                self.assertEqual(response.status_code, expected_code)
                self.assertEqual(
                    payload["components"]["traffic_logger"],
                    expected_status,
                )
                self.assertEqual(
                    payload["components"]["traffic_logger_dead_letter_count"],
                    dead_letters,
                )
                self.assertEqual(
                    payload["components"]["traffic_logger_overflow_count"],
                    overflows,
                )

    def test_failed_mongodb_initialization_is_retried(self):
        previous_client = database._client
        previous_database = database._database
        database._client = None
        database._database = None
        failed_client = MagicMock()
        failed_client.admin.command.side_effect = RuntimeError("simulated failure")
        successful_client = MagicMock()
        expected_database = MagicMock()
        successful_client.__getitem__.return_value = expected_database

        try:
            with patch("database.MONGODB_URI", "mongodb://example.invalid/test"):
                with patch(
                    "database.MongoClient",
                    side_effect=[failed_client, successful_client],
                ) as client_factory:
                    with self.assertRaises(RuntimeError):
                        database.get_database()
                    self.assertIs(database.get_database(), expected_database)

            failed_client.close.assert_called_once_with()
            self.assertEqual(client_factory.call_count, 2)
        finally:
            database._client = previous_client
            database._database = previous_database

    def test_wsgi_import_does_not_start_services(self):
        with patch("app.start_background_threads") as start_services:
            reloaded_wsgi = importlib.reload(wsgi)

        start_services.assert_not_called()
        self.assertIs(reloaded_wsgi.app, flask_app.app)

    def test_gunicorn_hooks_start_and_stop_services(self):
        config_path = Path(__file__).resolve().parents[1] / "gunicorn.conf.py"
        with patch.dict(os.environ, {"PORT": "4321"}):
            config = runpy.run_path(str(config_path))
        worker = SimpleNamespace(log=MagicMock())

        with patch("atexit.register") as register:
            with patch("app.initialize_mongodb", return_value=True) as initialize_db:
                with patch("app.start_background_threads", return_value=True) as start:
                    with patch("app.stop_background_threads") as stop:
                        config["post_worker_init"](worker)
                        config["worker_int"](worker)

        initialize_db.assert_called_once_with()
        start.assert_called_once_with()
        register.assert_called_once_with(stop)
        stop.assert_called_once_with()
        self.assertEqual(config["bind"], "0.0.0.0:4321")
        self.assertEqual(config["graceful_timeout"], 60)

    def test_local_development_server_stops_services_on_return_or_exception(self):
        for run_error in (None, RuntimeError("simulated server exit")):
            with self.subTest(run_error=run_error):
                with patch.object(flask_app.app, "run", side_effect=run_error) as run:
                    with patch("app.stop_background_threads") as stop_services:
                        if run_error is None:
                            flask_app.run_development_server(True, 5000)
                        else:
                            with self.assertRaisesRegex(
                                RuntimeError,
                                "simulated server exit",
                            ):
                                flask_app.run_development_server(True, 5000)

                run.assert_called_once_with(
                    debug=True,
                    host="0.0.0.0",
                    port=5000,
                )
                stop_services.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
