"""Feature preparation and road-isolated chronological LSTM datasets."""

from __future__ import annotations

from typing import Tuple

import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler

from prediction.dataset import create_train_validation_sequences

FEATURE_COLUMNS = [
    "vehicle_count",
    "waiting_time",
    "recommended_green_time",
    "density_code",
    "hour",
    "day_of_week",
    "day",
]


def _prepare_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Return one road's ordered, cleaned seven-feature time series.

    Identical feature rows at the same timestamp are collapsed. If records at
    one timestamp disagree on a model feature, that timestamp is excluded
    rather than choosing an arbitrary target.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=FEATURE_COLUMNS, dtype=float)
    if "timestamp" not in df.columns:
        raise ValueError("Traffic history must include a timestamp column.")

    feature_frame = df.copy()
    timestamps = pd.to_datetime(feature_frame["timestamp"], errors="coerce", utc=True)
    feature_frame["hour"] = timestamps.dt.hour.fillna(0)
    feature_frame["day_of_week"] = timestamps.dt.dayofweek.fillna(0)
    feature_frame["day"] = timestamps.dt.day.fillna(0)

    for column in ("vehicle_count", "waiting_time", "recommended_green_time"):
        if column not in feature_frame.columns:
            feature_frame[column] = 0
        feature_frame[column] = pd.to_numeric(feature_frame[column], errors="coerce").fillna(0)

    if "density_level" in feature_frame.columns:
        density = feature_frame["density_level"].astype("string").str.upper()
    else:
        density = pd.Series(pd.NA, index=feature_frame.index, dtype="string")
    feature_frame["density_code"] = density.map({"LOW": 0, "MEDIUM": 1, "HIGH": 2}).fillna(1)
    feature_frame["_timestamp"] = timestamps
    feature_frame = feature_frame.loc[feature_frame["_timestamp"].notna()]
    feature_frame = feature_frame[["_timestamp", *FEATURE_COLUMNS]].astype(
        {"_timestamp": "datetime64[ns, UTC]"}
    )

    distinct_rows = feature_frame.drop_duplicates(subset=["_timestamp", *FEATURE_COLUMNS])
    conflicting_timestamps = distinct_rows["_timestamp"].value_counts()
    conflicting_timestamps = conflicting_timestamps[conflicting_timestamps > 1].index
    feature_frame = feature_frame.loc[
        ~feature_frame["_timestamp"].isin(conflicting_timestamps)
    ]
    feature_frame = feature_frame.drop_duplicates(subset=["_timestamp"], keep="first")
    feature_frame = feature_frame.sort_values("_timestamp", kind="mergesort")
    return feature_frame[FEATURE_COLUMNS].astype(float).reset_index(drop=True)


def create_sequences(data: np.ndarray, sequence_length: int = 12) -> Tuple[np.ndarray, np.ndarray]:
    """Convert one road's features into next-record supervised windows."""
    if sequence_length <= 0 or len(data) <= sequence_length:
        raise ValueError("Not enough data to create LSTM sequences.")

    X = [data[index:index + sequence_length] for index in range(len(data) - sequence_length)]
    y = [data[index + sequence_length, 0] for index in range(len(data) - sequence_length)]
    return np.asarray(X, dtype=np.float32), np.asarray(y, dtype=np.float32)


def prepare_training_data(
    df: pd.DataFrame,
    sequence_length: int = 12,
    validation_split: float = 0.2,
) -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    MinMaxScaler,
    dict[str, dict[str, int]],
]:
    """Build road-isolated chronological datasets and fit scaling on train rows only."""
    if df is None or df.empty:
        raise ValueError("Input DataFrame is empty.")
    if "road_id" not in df.columns or "timestamp" not in df.columns:
        raise ValueError("Training history must include road_id and timestamp columns.")
    if sequence_length <= 0:
        raise ValueError("sequence_length must be positive.")
    if not 0 < validation_split < 1:
        raise ValueError("validation_split must be between 0 and 1.")

    road_frames: list[tuple[str, pd.DataFrame, int]] = []
    train_feature_frames = []
    for road_id, road_history in df.dropna(subset=["road_id"]).groupby("road_id", sort=True):
        features = _prepare_feature_frame(road_history)
        split_index = int(len(features) * (1 - validation_split))
        if split_index <= sequence_length or split_index >= len(features):
            continue
        road_frames.append((str(road_id), features, split_index))
        train_feature_frames.append(features.iloc[:split_index])

    if not road_frames:
        raise ValueError("No road has enough history for training and validation sequences.")

    scaler = MinMaxScaler()
    scaler.fit(pd.concat(train_feature_frames, ignore_index=True)[FEATURE_COLUMNS])

    train_inputs = []
    train_targets = []
    validation_inputs = []
    validation_targets = []
    sequence_counts: dict[str, dict[str, int]] = {}
    for road_id, features, split_index in road_frames:
        scaled_features = scaler.transform(features[FEATURE_COLUMNS]).astype(np.float32)
        X_train, y_train, X_val, y_val = create_train_validation_sequences(
            scaled_features,
            sequence_length=sequence_length,
            split_index=split_index,
        )
        train_inputs.append(X_train)
        train_targets.append(y_train)
        validation_inputs.append(X_val)
        validation_targets.append(y_val)
        sequence_counts[road_id] = {
            "training": len(X_train),
            "validation": len(X_val),
        }

    return (
        np.concatenate(train_inputs),
        np.concatenate(train_targets),
        np.concatenate(validation_inputs),
        np.concatenate(validation_targets),
        scaler,
        sequence_counts,
    )


def inverse_scale_vehicle_count(scaled_values: np.ndarray, scaler: MinMaxScaler) -> np.ndarray:
    """Invert the scaler's affine transform for the first (vehicle-count) feature."""
    values = np.asarray(scaled_values, dtype=np.float64)
    return (values - scaler.min_[0]) / scaler.scale_[0]
