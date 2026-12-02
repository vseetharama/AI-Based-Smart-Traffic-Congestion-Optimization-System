# PyTorch Traffic Prediction

The prediction package trains and serves the next-record vehicle-count LSTM using the existing MongoDB `traffic_logs` collection.

## Model and features

- Input: 12 historical records from one road, each with seven features.
- Feature order: `vehicle_count`, `waiting_time`, `recommended_green_time`, `density_code`, `hour`, `day_of_week`, `day` (day of month).
- Architecture: 64-unit LSTM, 32-unit ReLU dense layer, and one regression output.
- Training: Adam, MSE loss, MAE monitoring; defaults are 10 epochs and batch size 16.
- The target is the next recorded vehicle count. Historical intervals are irregular, so the model does not predict a fixed time horizon.

Training splits each road chronologically. Sequences are built separately per road; validation inputs start with that road's preceding training observations and never cross a road boundary. The MinMaxScaler is fit only on training rows and reused at inference. Validation MAE and RMSE are converted back to vehicle-count units.

## Training and artifacts

From `backend/`, run:

```powershell
python -m prediction.train
```

The training command reads `traffic_logs` and saves:

- `backend/models/traffic_predictor.pth`
- `backend/models/traffic_scaler.pkl`

It also writes validation metrics and a small actual-versus-predicted sample to `backend/uploads/`. The `.pth` file contains the PyTorch state dict; the scaler is a matching scikit-learn `MinMaxScaler` pickle. The TensorFlow/Keras artifacts are retained but are not loaded by this runtime.

## Runtime behavior and data limitations

Runtime prediction uses the latest 12 distinct, usable records for one road. It returns an error when history or either artifact is unavailable; the worker then retains its existing fallback to the current vehicle count.

The collection contains records matching the project's synthetic historical CSV generator. Other records do not have a source marker, so their provenance cannot be confirmed from the database schema. The data also has duplicate timestamps, irregular intervals, and long gaps. Conflicting feature rows at the same timestamp are excluded from training; identical duplicates are collapsed. Validation is not an independent test set, and metrics must not be presented as verified real-world prediction accuracy.
