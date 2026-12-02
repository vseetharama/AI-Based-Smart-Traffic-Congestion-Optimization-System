This folder stores local prediction-model artifacts and is excluded from Git.

The PyTorch runtime expects a matching model/scaler pair:

- `traffic_predictor.pth` — PyTorch model state dict.
- `traffic_scaler.pkl` — fitted seven-feature MinMaxScaler.

The prior `traffic_predictor.keras` and `scaler.pkl` files are retained unchanged for reference/rollback; the PyTorch runtime does not load them.
