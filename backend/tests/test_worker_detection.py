import sys
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as flask_app
import shared_state
import worker as worker_module
from traffic_controller import TrafficController


class OneFrameCapture:
    def __init__(self, worker):
        self.worker = worker
        self.read_count = 0

    def isOpened(self):
        return True

    def set(self, property_id, value):
        return True

    def read(self):
        if self.read_count:
            return False, None
        self.read_count += 1
        self.worker.is_running = False
        return True, object()

    def release(self):
        pass


class WorkerDetectionTests(unittest.TestCase):
    def test_open_video_enables_opencv_orientation_metadata(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.set.return_value = True

        with (
            patch.object(worker_module, "load_yolo_model", return_value=object()),
            patch.object(worker_module.cv2, "VideoCapture", return_value=capture),
        ):
            worker = worker_module.Worker("road1", "video.mp4")
            worker._open_video()

        capture.set.assert_called_once_with(worker_module.cv2.CAP_PROP_ORIENTATION_AUTO, 1)

    def test_open_video_fails_if_orientation_metadata_cannot_be_enabled(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.set.return_value = False

        with (
            patch.object(worker_module, "load_yolo_model", return_value=object()),
            patch.object(worker_module.cv2, "VideoCapture", return_value=capture),
        ):
            worker = worker_module.Worker("road1", "video.mp4")
            with self.assertRaisesRegex(IOError, "Cannot enable automatic video orientation"):
                worker._open_video()

        capture.release.assert_called_once_with()
        self.assertIsNone(worker.capture)

    def test_all_roads_detect_and_update_while_green_including_zero_counts(self):
        road_ids = ["road1", "road2", "road3", "road4"]
        road_state = {
            road_id: {
                "vehicle_count": 9,
                "predicted_vehicle_count": 9,
                "density_score": 0.3,
                "density_level": "LOW",
                "prediction_status": "pending",
                "recommended_green_time": 40,
                "signal_status": "red",
                "last_updated": None,
            }
            for road_id in road_ids
        }

        with (
            patch.object(worker_module, "road_results", road_state),
            patch.object(worker_module, "road_results_lock", threading.Lock()),
            patch.object(worker_module, "load_yolo_model", return_value=object()),
            patch.object(worker_module.os.path, "exists", return_value=True),
            patch.object(worker_module, "get_recent_history", return_value=None),
            patch.object(
                worker_module,
                "predict_next_vehicle_count",
                return_value={"status": "error", "message": "prediction unavailable"},
            ),
            patch.object(worker_module, "detect_vehicles", return_value=(0, [], None)) as detect,
            patch.object(worker_module.cv2, "VideoCapture") as video_capture,
        ):
            for road_id in road_ids:
                worker = worker_module.Worker(road_id, "video.mp4", frame_skip=1)
                video_capture.return_value = OneFrameCapture(worker)
                with patch.object(
                    shared_state,
                    "controller_state",
                    {"current_green_road": road_id, "current_timer": 20},
                ):
                    worker.process_loop()

                self.assertEqual(road_state[road_id]["vehicle_count"], 0)
                self.assertIsNotNone(road_state[road_id]["last_updated"])

            self.assertEqual(detect.call_count, len(road_ids))

    def test_zero_count_with_timestamp_is_not_reported_as_no_video(self):
        controller = TrafficController.__new__(TrafficController)
        timestamp = datetime.now(timezone.utc)
        summaries = controller._build_road_summaries(
            {
                "road1": {
                    "vehicle_count": 0,
                    "density_level": "LOW",
                    "last_updated": timestamp,
                    "prediction": "unknown",
                },
                "road2": {
                    "vehicle_count": 0,
                    "density_level": "LOW",
                    "last_updated": None,
                    "prediction": "unknown",
                },
            },
            current_green_road=None,
            current_timer=0,
        )

        self.assertEqual(summaries["road1"]["prediction"], "unknown")
        self.assertEqual(summaries["road1"]["density_level"], "LOW")
        self.assertEqual(summaries["road2"]["prediction"], "No Video")

    def test_dashboard_returns_fresh_stale_and_no_data_statuses(self):
        now = datetime.now(timezone.utc)
        road_results = {
            "road1": {"vehicle_count": 0, "last_updated": now},
            "road2": {"vehicle_count": 3, "last_updated": now - timedelta(seconds=11)},
            "road3": {"vehicle_count": 0, "last_updated": None},
            "road4": {"vehicle_count": 0, "last_updated": now},
        }
        controller_state = {
            "current_green_road": "road4",
            "current_timer": 20,
            "road_summaries": {
                road_id: {"vehicle_count": -1, "signal_status": "RED"}
                for road_id in road_results
            },
            "timestamp": now.isoformat(),
            "system_status": "RUNNING",
        }

        with (
            patch.object(flask_app, "road_results", road_results),
            patch.object(flask_app, "controller_state", controller_state),
        ):
            response = flask_app.app.test_client().get("/dashboard")

        self.assertEqual(response.status_code, 200)
        summaries = response.get_json()["road_summaries"]
        self.assertEqual(summaries["road1"]["vehicle_count"], 0)
        self.assertEqual(summaries["road1"]["detection_status"], "fresh")
        self.assertEqual(summaries["road2"]["detection_status"], "stale")
        self.assertEqual(summaries["road3"]["detection_status"], "no_data")
        self.assertIsNone(summaries["road3"]["last_updated"])
        self.assertEqual(summaries["road4"]["detection_status"], "fresh")


if __name__ == "__main__":
    unittest.main()
