"""PyTorch prediction service for the traffic LSTM."""

from __future__ import annotations

import pickle
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
import torch
from sklearn.preprocessing import MinMaxScaler

from prediction.lstm_model import build_lstm_model
from prediction.preprocessing import _prepare_feature_frame, inverse_scale_vehicle_count


MODEL_DIR = Path(__file__).resolve().parent.parent / "models"
MODEL_PATH = MODEL_DIR / "traffic_predictor.pth"
SCALER_PATH = MODEL_DIR / "traffic_scaler.pkl"
SEQUENCE_LENGTH = 12
FEATURE_COUNT = 7

_MODEL = None
_SCALER: Optional[MinMaxScaler] = None
_MODEL_LOCK = threading.Lock()


def _load_model_and_scaler() -> tuple[torch.nn.Module, MinMaxScaler]:
    """Load a compatible PyTorch state dict and its matching scaler once."""
    global _MODEL, _SCALER
    with _MODEL_LOCK:
        if _MODEL is not None and _SCALER is not None:
            return _MODEL, _SCALER

        if not MODEL_PATH.exists() or not SCALER_PATH.exists():
            raise FileNotFoundError("Trained PyTorch model or scaler not found. Run training first.")

        scaler: MinMaxScaler
        with SCALER_PATH.open("rb") as handle:
            scaler = pickle.load(handle)
        if getattr(scaler, "n_features_in_", None) != FEATURE_COUNT:
            raise ValueError(f"Expected a scaler fitted on {FEATURE_COUNT} features.")

        model = build_lstm_model(input_shape=(SEQUENCE_LENGTH, FEATURE_COUNT))
        state_dict = torch.load(MODEL_PATH, map_location="cpu", weights_only=True)
        model.load_state_dict(state_dict)
        model.eval()
        _MODEL, _SCALER = model, scaler
        return _MODEL, _SCALER


def predict_next_vehicle_count(
    history_df: pd.DataFrame,
    road_id: Optional[Any] = None,
) -> dict[str, Any]:
    """Predict the vehicle count in the next recorded row for one road."""
    if history_df is None or history_df.empty:
        return {
            "road_id": road_id,
            "predicted_vehicle_count": None,
            "prediction_time": datetime.now(timezone.utc).isoformat(),
            "model_version": "v2.0",
            "status": "error",
            "message": "No history supplied for prediction.",
        }

    try:
        if "road_id" in history_df.columns:
            road_ids = history_df["road_id"].dropna().astype(str).unique()
            if len(road_ids) > 1:
                raise ValueError("Prediction history must contain records for only one road.")
            if road_id is not None and len(road_ids) == 1 and road_ids[0] != str(road_id):
                raise ValueError("Prediction history road_id does not match the requested road.")

        feature_frame = _prepare_feature_frame(history_df)
        if len(feature_frame) < SEQUENCE_LENGTH:
            raise ValueError(
                f"At least {SEQUENCE_LENGTH} distinct, usable records are required; "
                f"received {len(feature_frame)}."
            )

        model, scaler = _load_model_and_scaler()
        scaled_features = scaler.transform(feature_frame).astype(np.float32)
        sequence = torch.from_numpy(scaled_features[-SEQUENCE_LENGTH:]).unsqueeze(0)
        with torch.inference_mode():
            scaled_prediction = float(model(sequence).item())
        vehicle_count = float(
            inverse_scale_vehicle_count(np.asarray([scaled_prediction]), scaler)[0]
        )

        return {
            "road_id": road_id,
            "predicted_vehicle_count": round(vehicle_count, 2),
            "prediction_time": datetime.now(timezone.utc).isoformat(),
            "model_version": "v2.0",
            "status": "success",
        }
    except Exception as exc:
        return {
            "road_id": road_id,
            "predicted_vehicle_count": None,
            "prediction_time": datetime.now(timezone.utc).isoformat(),
            "model_version": "v2.0",
            "status": "error",
            "message": str(exc),
        }
