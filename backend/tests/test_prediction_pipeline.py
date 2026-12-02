import sys
import pickle
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import torch
from sklearn.preprocessing import MinMaxScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction import predictor, train
from prediction.data_loader import load_traffic_history
from prediction.dataset import create_train_validation_sequences
from prediction.evaluation import calculate_regression_metrics, evaluate_model
from prediction.lstm_model import build_lstm_model
from prediction.preprocessing import (
    FEATURE_COLUMNS,
    _prepare_feature_frame,
    inverse_scale_vehicle_count,
    prepare_training_data,
)
from prediction.utils import format_prediction_output, validate_history_frame
from traffic_controller import TrafficController


def make_history(roads=("road1",), row_count=30):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for road_index, road_id in enumerate(roads):
        for index in range(row_count):
            vehicle_count = road_index * 100 + 10 + index
            rows.append({
                "timestamp": start + timedelta(minutes=5 * index),
                "road_id": road_id,
                "vehicle_count": vehicle_count,
                "waiting_time": index % 20,
                "recommended_green_time": 40 + (index % 3) * 10,
                "density_level": ("LOW", "MEDIUM", "HIGH")[index % 3],
            })
    return pd.DataFrame(rows)


class PredictionPipelineTests(unittest.TestCase):
    def test_load_traffic_history_returns_dataframe(self):
        df = load_traffic_history()
        self.assertIsInstance(df, pd.DataFrame)

    def test_model_preserves_requested_lstm_architecture(self):
        model = build_lstm_model(input_shape=(12, 7))
        self.assertIsInstance(model.lstm, torch.nn.LSTM)
        self.assertEqual(model.lstm.input_size, 7)
        self.assertEqual(model.lstm.hidden_size, 64)
        self.assertEqual(model.dense.out_features, 32)
        self.assertIsInstance(model.relu, torch.nn.ReLU)
        self.assertEqual(model.output.out_features, 1)
        self.assertEqual(model(torch.zeros(3, 12, 7)).shape, (3,))

    def test_feature_order_and_density_encoding_are_preserved(self):
        history = make_history(row_count=3)
        features = _prepare_feature_frame(history)
        self.assertEqual(features.columns.tolist(), FEATURE_COLUMNS)
        self.assertEqual(features["density_code"].tolist(), [0.0, 1.0, 2.0])

    def test_prepare_training_data_requires_enough_rows(self):
        sample = make_history(row_count=3)
        with self.assertRaises(ValueError):
            prepare_training_data(sample, sequence_length=4)

    def test_training_split_is_roadwise_chronological_and_scaler_is_train_only(self):
        history = make_history(roads=("road1", "road2"), row_count=30)
        history.loc[history["timestamp"] == history["timestamp"].max(), "vehicle_count"] = 2000

        X_train, y_train, X_val, y_val, scaler, sequence_counts = prepare_training_data(history)

        self.assertEqual(scaler.data_min_[0], 10)
        self.assertEqual(scaler.data_max_[0], 133)
        self.assertEqual(sequence_counts, {
            "road1": {"training": 12, "validation": 6},
            "road2": {"training": 12, "validation": 6},
        })
        self.assertEqual((len(X_train), len(y_train)), (24, 24))
        self.assertEqual((len(X_val), len(y_val)), (12, 12))
        self.assertTrue(
            np.allclose(
                np.diff(X_train[:, :, 0], axis=1),
                scaler.scale_[0],
                rtol=1e-5,
                atol=1e-6,
            )
        )

    def test_validation_windows_start_with_same_road_training_tail(self):
        scaled_features = np.arange(20 * 7, dtype=np.float32).reshape(20, 7)
        _, _, X_val, y_val = create_train_validation_sequences(
            scaled_features,
            sequence_length=3,
            split_index=12,
        )

        np.testing.assert_array_equal(X_val[0], scaled_features[9:12])
        self.assertEqual(y_val[0], scaled_features[12, 0])
        np.testing.assert_array_equal(X_val[1], scaled_features[10:13])

    def test_duplicate_timestamps_are_collapsed_or_excluded_when_conflicting(self):
        history = make_history(row_count=40)
        identical_duplicate = history.iloc[[5]].copy()
        conflicting_duplicate = history.iloc[[8]].copy()
        conflicting_duplicate.loc[:, "vehicle_count"] += 50
        history = pd.concat(
            [history, identical_duplicate, conflicting_duplicate],
            ignore_index=True,
        )

        _, _, _, _, _, sequence_counts = prepare_training_data(history)

        self.assertEqual(
            sequence_counts["road1"],
            {"training": 19, "validation": 8},
        )

    def test_inverse_vehicle_count_scaling_matches_sklearn_inverse(self):
        raw = np.array([
            [10, 1, 40, 0, 1, 2, 3],
            [30, 2, 60, 2, 5, 6, 7],
        ], dtype=float)
        scaler = MinMaxScaler().fit(raw)
        scaled_target = np.array([0.25, 0.75])
        expected = scaler.inverse_transform(
            np.column_stack([scaled_target, np.zeros((2, 6))])
        )[:, 0]
        np.testing.assert_allclose(
            inverse_scale_vehicle_count(scaled_target, scaler),
            expected,
        )

    def test_training_saves_model_and_scaler_and_predicts_each_road(self):
        history = make_history(
            roads=("road1", "road2", "road3", "road4"),
            row_count=30,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = Path(temp_dir) / "models"
            output_dir = Path(temp_dir) / "reports"
            with patch.object(train, "load_traffic_history", return_value=history):
                original_thread_count = torch.get_num_threads()
                result = train.train_model(
                    epochs=1,
                    batch_size=8,
                    output_dir=output_dir,
                    model_dir=model_dir,
                )

            self.assertEqual(torch.get_num_threads(), original_thread_count)
            self.assertEqual(result["status"], "success", result)
            self.assertTrue(Path(result["model_path"]).is_file())
            self.assertTrue(Path(result["scaler_path"]).is_file())
            self.assertEqual(result["training_sequence_count"], 48)
            self.assertEqual(result["validation_sequence_count"], 24)
            self.assertEqual(result["evaluation_metrics"]["units"], "vehicle_count")
            self.assertTrue(Path(result["metrics_path"]).is_file())
            self.assertTrue(Path(result["comparison_path"]).is_file())

            with (
                patch.object(predictor, "MODEL_PATH", Path(result["model_path"])),
                patch.object(predictor, "SCALER_PATH", Path(result["scaler_path"])),
            ):
                predictor._MODEL = None
                predictor._SCALER = None
                for road_id in ("road1", "road2", "road3", "road4"):
                    road_history = history.loc[history["road_id"] == road_id]
                    response = predictor.predict_next_vehicle_count(road_history, road_id)
                    self.assertEqual(
                        set(response),
                        {
                            "road_id",
                            "predicted_vehicle_count",
                            "prediction_time",
                            "model_version",
                            "status",
                        },
                    )
                    self.assertEqual(response["road_id"], road_id)
                    self.assertEqual(response["status"], "success")
                    self.assertIsInstance(response["predicted_vehicle_count"], float)
                    self.assertIsInstance(response["prediction_time"], str)
                    self.assertEqual(response["model_version"], "v2.0")
                predictor._MODEL = None
                predictor._SCALER = None

    def test_insufficient_history_returns_existing_error_shape(self):
        response = predictor.predict_next_vehicle_count(make_history(row_count=11), "road1")
        self.assertEqual(
            set(response),
            {
                "road_id",
                "predicted_vehicle_count",
                "prediction_time",
                "model_version",
                "status",
                "message",
            },
        )
        self.assertIsNone(response["predicted_vehicle_count"])
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["model_version"], "v2.0")
        self.assertIsInstance(response["message"], str)

    def test_missing_model_or_scaler_returns_prediction_error(self):
        history = make_history(row_count=15)
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir) / "present.pth"
            scaler_path = Path(temp_dir) / "present.pkl"
            torch.save(build_lstm_model((12, 7)).state_dict(), model_path)
            scaler = MinMaxScaler().fit(np.arange(14, dtype=float).reshape(2, 7))
            with scaler_path.open("wb") as handle:
                pickle.dump(scaler, handle)

            for selected_model_path, selected_scaler_path in (
                (Path(temp_dir) / "missing.pth", scaler_path),
                (model_path, Path(temp_dir) / "missing.pkl"),
            ):
                with (
                    patch.object(predictor, "MODEL_PATH", selected_model_path),
                    patch.object(predictor, "SCALER_PATH", selected_scaler_path),
                ):
                    predictor._MODEL = None
                    predictor._SCALER = None
                    response = predictor.predict_next_vehicle_count(history, "road1")
                    self.assertEqual(response["status"], "error")
                    self.assertIsNone(response["predicted_vehicle_count"])
                    self.assertIn("not found", response["message"])
                    predictor._MODEL = None
                    predictor._SCALER = None

    def test_prediction_rejects_mixed_road_history(self):
        history = make_history(roads=("road1", "road2"), row_count=12)
        response = predictor.predict_next_vehicle_count(history, "road1")
        self.assertEqual(response["status"], "error")
        self.assertIn("only one road", response["message"])

    def test_controller_hybrid_score_and_fallback_are_unchanged(self):
        controller = TrafficController.__new__(TrafficController)
        self.assertEqual(
            controller._hybrid_score({
                "vehicle_count": 10,
                "predicted_vehicle_count": 20,
                "prediction_status": "success",
            }),
            14.0,
        )
        self.assertEqual(
            controller._hybrid_score({
                "vehicle_count": 10,
                "predicted_vehicle_count": 20,
                "prediction_status": "failure",
            }),
            10.0,
        )

    def test_validate_history_frame(self):
        valid_df = pd.DataFrame({"timestamp": [1], "vehicle_count": [2]})
        self.assertTrue(validate_history_frame(valid_df))

    def test_format_prediction_output(self):
        payload = format_prediction_output({
            "road_id": "road1",
            "predicted_vehicle_count": 37.0,
            "status": "success",
        })
        self.assertEqual(payload["road_id"], "road1")
        self.assertEqual(payload["predicted_vehicle_count"], 37.0)

    def test_evaluate_model_returns_metrics(self):
        metrics = evaluate_model([1, 2, 3], [1, 2, 4])
        self.assertIn("mae", metrics)
        self.assertIn("rmse", metrics)
        self.assertGreaterEqual(metrics["mae"], 0)

    def test_calculate_regression_metrics(self):
        metrics = calculate_regression_metrics([1, 2, 3], [1, 2, 4])
        self.assertAlmostEqual(metrics["mae"], 0.3333333333, places=6)
        self.assertAlmostEqual(metrics["rmse"], 0.5773502692, places=6)


if __name__ == "__main__":
    unittest.main()
