"""Dataset helpers for training and validation splits.

Purpose:
Split the prepared LSTM sequences into training and validation sets while
keeping the workflow simple and reusable.
"""

from __future__ import annotations

from typing import Tuple

import numpy as np


def create_train_validation_sequences(
    scaled_features: np.ndarray,
    sequence_length: int,
    split_index: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Create chronological windows for one road without crossing its split."""
    if scaled_features.ndim != 2 or scaled_features.shape[1] == 0:
        raise ValueError("scaled_features must be a two-dimensional feature array.")
    if sequence_length <= 0:
        raise ValueError("sequence_length must be positive.")
    if split_index <= sequence_length or split_index >= len(scaled_features):
        raise ValueError("The road does not have enough rows for chronological train/validation sequences.")

    train_targets = range(sequence_length, split_index)
    validation_targets = range(split_index, len(scaled_features))

    X_train = np.stack(
        [scaled_features[index - sequence_length:index] for index in train_targets]
    ).astype(np.float32)
    y_train = np.asarray(
        [scaled_features[index, 0] for index in train_targets],
        dtype=np.float32,
    )
    X_val = np.stack(
        [scaled_features[index - sequence_length:index] for index in validation_targets]
    ).astype(np.float32)
    y_val = np.asarray(
        [scaled_features[index, 0] for index in validation_targets],
        dtype=np.float32,
    )
    return X_train, y_train, X_val, y_val


def train_test_split_sequences(X: np.ndarray, y: np.ndarray, validation_split: float = 0.2) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Split the LSTM sequences into train/validation sets.

    Purpose:
    Reserve a portion of the data for validation so that overfitting can be
    detected during model training.

    Parameters:
    X : LSTM input sequences.
    y : target values.
    validation_split : fraction of data used for validation.

    Returns:
    X_train, X_val, y_train, y_val
    """
    if X.shape[0] < 2:
        raise ValueError("Not enough sequences to split into train and validation sets.")

    split_index = int(len(X) * (1 - validation_split))
    split_index = max(1, min(split_index, len(X) - 1))

    X_train, X_val = X[:split_index], X[split_index:]
    y_train, y_val = y[:split_index], y[split_index:]
    return X_train, X_val, y_train, y_val
