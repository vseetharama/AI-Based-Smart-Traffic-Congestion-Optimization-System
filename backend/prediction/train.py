"""Train and evaluate the PyTorch LSTM traffic prediction model."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import pickle
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from prediction.data_loader import load_traffic_history
from prediction.evaluation import calculate_regression_metrics
from prediction.lstm_model import build_lstm_model
from prediction.preprocessing import inverse_scale_vehicle_count, prepare_training_data


MODEL_DIR = Path(__file__).resolve().parent.parent / "models"
MODEL_PATH = MODEL_DIR / "traffic_predictor.pth"
SCALER_PATH = MODEL_DIR / "traffic_scaler.pkl"

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "uploads"
logger = logging.getLogger(__name__)


def _build_actual_vs_predicted_samples(
    y_val: np.ndarray,
    predictions: np.ndarray,
    scaler: Any,
    limit: int = 10,
) -> list[dict[str, float]]:
    actual_values = inverse_scale_vehicle_count(y_val, scaler)
    predicted_values = inverse_scale_vehicle_count(predictions, scaler)
    return [
        {
            "index": int(index),
            "actual_vehicle_count": float(actual),
            "predicted_vehicle_count": float(predicted),
            "error": float(actual) - float(predicted),
        }
        for index, (actual, predicted) in enumerate(
            zip(actual_values[:limit], predicted_values[:limit])
        )
    ]


def _save_json(path: Path, data: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def _save_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _evaluate_scaled(
    model: nn.Module,
    loader: DataLoader,
) -> tuple[float, float, np.ndarray]:
    model.eval()
    squared_error = 0.0
    absolute_error = 0.0
    sample_count = 0
    predictions = []
    with torch.inference_mode():
        for features, targets in loader:
            batch_predictions = model(features)
            squared_error += nn.functional.mse_loss(
                batch_predictions, targets, reduction="sum"
            ).item()
            absolute_error += torch.abs(batch_predictions - targets).sum().item()
            sample_count += len(targets)
            predictions.append(batch_predictions.cpu().numpy())

    return (
        squared_error / sample_count,
        absolute_error / sample_count,
        np.concatenate(predictions).astype(np.float32),
    )


def train_model(
    sequence_length: int = 12,
    epochs: int = 10,
    batch_size: int = 16,
    output_dir: Path | str | None = None,
    model_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Train on chronological per-road sequences and save a PyTorch model/scaler."""
    df = load_traffic_history()
    if df.empty or "timestamp" not in df.columns:
        return {
            "status": "error",
            "message": "No usable traffic history found in MongoDB.",
        }

    original_thread_count = torch.get_num_threads()
    try:
        torch.set_num_threads(1)
        if epochs <= 0 or batch_size <= 0:
            raise ValueError("epochs and batch_size must be positive.")
        X_train, y_train, X_val, y_val, scaler, sequence_counts = prepare_training_data(
            df,
            sequence_length=sequence_length,
            validation_split=0.2,
        )

        model = build_lstm_model(input_shape=(sequence_length, X_train.shape[2]))
        optimizer = torch.optim.Adam(model.parameters(), lr=0.001)
        criterion = nn.MSELoss()
        train_loader = DataLoader(
            TensorDataset(torch.from_numpy(X_train), torch.from_numpy(y_train)),
            batch_size=batch_size,
            shuffle=True,
        )
        validation_loader = DataLoader(
            TensorDataset(torch.from_numpy(X_val), torch.from_numpy(y_val)),
            batch_size=batch_size,
            shuffle=False,
        )

        training_history: dict[str, list[float]] = {
            "loss": [],
            "val_loss": [],
            "mae": [],
            "val_mae": [],
        }
        for epoch in range(epochs):
            model.train()
            total_squared_error = 0.0
            total_absolute_error = 0.0
            sample_count = 0
            for features, targets in train_loader:
                optimizer.zero_grad(set_to_none=True)
                predictions = model(features)
                loss = criterion(predictions, targets)
                loss.backward()
                optimizer.step()

                batch_count = len(targets)
                total_squared_error += loss.detach().item() * batch_count
                total_absolute_error += (
                    torch.abs(predictions.detach() - targets).sum().item()
                )
                sample_count += batch_count

            training_loss = total_squared_error / sample_count
            training_mae = total_absolute_error / sample_count
            validation_loss, validation_mae, _ = _evaluate_scaled(model, validation_loader)
            training_history["loss"].append(training_loss)
            training_history["val_loss"].append(validation_loss)
            training_history["mae"].append(training_mae)
            training_history["val_mae"].append(validation_mae)
            logger.info(
                "Epoch %d/%d | loss=%.6f | val_loss=%.6f | mae=%.6f | val_mae=%.6f",
                epoch + 1,
                epochs,
                training_loss,
                validation_loss,
                training_mae,
                validation_mae,
            )

        _, _, scaled_predictions = _evaluate_scaled(model, validation_loader)
        actual_values = inverse_scale_vehicle_count(y_val, scaler)
        predicted_values = inverse_scale_vehicle_count(scaled_predictions, scaler)
        evaluation_metrics = calculate_regression_metrics(
            actual_values.tolist(),
            predicted_values.tolist(),
        )

        selected_model_dir = Path(model_dir) if model_dir is not None else MODEL_DIR
        selected_output_dir = Path(output_dir) if output_dir is not None else OUTPUT_DIR
        selected_model_dir.mkdir(parents=True, exist_ok=True)
        selected_output_dir.mkdir(parents=True, exist_ok=True)
        model_path = selected_model_dir / "traffic_predictor.pth"
        scaler_path = selected_model_dir / "traffic_scaler.pkl"
        metrics_path = selected_output_dir / "prediction_evaluation_metrics.json"
        comparison_path = selected_output_dir / "prediction_actual_vs_predicted.csv"

        torch.save(model.state_dict(), model_path)
        with scaler_path.open("wb") as handle:
            pickle.dump(scaler, handle)

        result = {
            "status": "success",
            "message": "Model trained successfully.",
            "model_path": str(model_path),
            "scaler_path": str(scaler_path),
            "metrics_path": str(metrics_path),
            "comparison_path": str(comparison_path),
            "training_sequence_count": int(len(X_train)),
            "validation_sequence_count": int(len(X_val)),
            "sequence_counts_by_road": sequence_counts,
            "training_history": {
                key: float(values[-1]) for key, values in training_history.items()
            },
            "evaluation_metrics": {
                "mae": evaluation_metrics["mae"],
                "rmse": evaluation_metrics["rmse"],
                "units": "vehicle_count",
            },
        }
        _save_json(metrics_path, result)
        _save_csv(
            comparison_path,
            _build_actual_vs_predicted_samples(y_val, scaled_predictions, scaler),
        )
        return result
    except Exception as exc:
        logger.exception("Training failed")
        return {
            "status": "error",
            "message": f"Training failed: {exc}",
        }
    finally:
        torch.set_num_threads(original_thread_count)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    parser = argparse.ArgumentParser(description="Train the PyTorch traffic LSTM.")
    parser.add_argument("--sequence-length", type=int, default=12)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR))
    args = parser.parse_args()

    logger.info("Starting training pipeline")
    result = train_model(
        sequence_length=args.sequence_length,
        epochs=args.epochs,
        batch_size=args.batch_size,
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
