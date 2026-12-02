"""PyTorch LSTM model for next-record vehicle-count prediction."""

from __future__ import annotations

import torch
from torch import nn


class TrafficLSTM(nn.Module):
    """LSTM regression model with the existing traffic-prediction architecture."""

    def __init__(self, input_size: int, hidden_size: int = 64, dense_size: int = 32) -> None:
        super().__init__()
        self.lstm = nn.LSTM(input_size=input_size, hidden_size=hidden_size, batch_first=True)
        self.dense = nn.Linear(hidden_size, dense_size)
        self.relu = nn.ReLU()
        self.output = nn.Linear(dense_size, 1)

    def forward(self, sequence: torch.Tensor) -> torch.Tensor:
        _, (hidden_state, _) = self.lstm(sequence)
        final_hidden_state = hidden_state[-1]
        return self.output(self.relu(self.dense(final_hidden_state))).squeeze(-1)


def build_lstm_model(input_shape: tuple[int, int]) -> TrafficLSTM:
    """Build the 64-unit LSTM, 32-unit ReLU dense, one-output network."""
    if len(input_shape) != 2 or any(dimension <= 0 for dimension in input_shape):
        raise ValueError("input_shape must contain positive timestep and feature dimensions.")
    return TrafficLSTM(input_size=input_shape[1])
