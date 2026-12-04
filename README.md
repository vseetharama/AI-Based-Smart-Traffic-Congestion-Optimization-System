# AI-Based Smart Traffic Congestion Optimization System

A four-approach traffic-monitoring prototype that analyzes uploaded road videos, estimates vehicle counts, assigns software signal states, records traffic snapshots, and presents live and historical views in a web dashboard.

> **Scope:** This repository implements a software prototype. It does not connect to physical traffic lights, process live CCTV/IP streams, or provide a validated measurement of congestion reduction.

## What is implemented

- Upload up to four video files and assign them to `road1`–`road4`.
- Read uploaded files with OpenCV and sample every fifth frame by default.
- Run the local Ultralytics YOLOv8n checkpoint and count detections for COCO classes car (2), motorcycle (3), bus (5), and truck (7).
- Convert per-frame counts into LOW/MEDIUM/HIGH density labels and fixed green-time recommendations.
- Optionally predict a next vehicle count with an LSTM model and use successful predictions in road selection.
- Select software signal states and expose them through a Flask API.
- Store selected traffic snapshots in MongoDB and serve analytics and PDF/CSV reports.
- Display dashboard, upload, analytics, project overview, and team pages in the React frontend.

## System overview

```text
Browser (React/Vite)
  ├─ POST /upload ──> Flask saves video and assigns it to a road worker
  ├─ GET /dashboard ─> Flask returns shared controller/worker state
  ├─ GET /analytics/* and /reports/* ─> Flask queries MongoDB
  └─ Polls dashboard approximately once per second

Four road workers
  └─ OpenCV frame sampling -> YOLO detection -> count/density/timing
       -> optional LSTM prediction -> shared road state
                                      |
Traffic controller <-----------------+
  └─ Selects the highest-scoring eligible red road -> shared signal state
       └─ Background logger queues selected snapshots -> MongoDB traffic_logs

LSTM training (separate command)
  └─ MongoDB traffic_logs -> preprocessing/sequences -> trained model + scaler
```

### Density and signal timing

For a sampled frame with `N` detected vehicles, the worker computes:

```text
density_score = round(min(N / 30, 1.0), 3)
```

The score is classified as HIGH at 0.67 or above, MEDIUM from 0.33 up to (but not including) 0.67, and LOW below 0.33. The recommended green times are 120 seconds for HIGH, 60 seconds for MEDIUM, and 40 seconds for LOW.

When a prediction is available, the controller scores a road as `0.6 * current_vehicle_count + 0.4 * predicted_vehicle_count`; otherwise it uses the current count. It selects among red roads and breaks ties in favor of the lower road number. The prediction affects road selection, not the green-time mapping. This is software state only, not a physical signal-control interface.

Each selected road receives its density-based GREEN duration, subject to the existing fairness cap, followed by a 10-second YELLOW interval. The next road's waiting time counts down over that same interval: the current road turns YELLOW at 10 seconds remaining, and the next road turns GREEN directly when the countdown reaches zero. The controller does not insert an ALL-RED phase between roads.

## Repository map

```text
backend/
  app.py                     Flask routes and background thread startup
  worker.py                  Video reading, detection, density, prediction
  traffic_controller.py      Signal selection and waiting-time estimates
  shared_state.py            In-process road/controller state and locks
  yolotest.py                YOLO loading, inference, and video utility
  traffic_logger.py          Queued MongoDB snapshot logging
  database.py                MongoDB connection configuration
  analytics.py, reports.py   Historical summaries and CSV/PDF exports
  prediction/                LSTM preprocessing, training, inference, metrics
  tools/                     Dataset generation/import and analysis utilities
  tests/                     Backend unit tests
  models/                    Local prediction model and scaler (not tracked)
  uploads/                   Local videos, datasets, and generated reports
frontend/
  src/pages/                 Home, dashboard, analytics, upload, team pages
  src/components/            Reusable page, chart, road, signal, and upload UI
  src/api/trafficApi.js      Frontend-to-Flask requests
local-only/
  dev-notes/                 Local project and presentation notes
  backend-scratch/           Local experiments and scratch files
.github/workflows/           Frontend CI and Python syntax-check workflows
```

The `backend/models/` and `backend/uploads/` paths contain local artifacts and are excluded from Git. The YOLO weights file (`backend/yolov8n.pt`) is also excluded; provide the expected checkpoint locally before starting workers.

## Requirements and setup

Declared versions include Python 3.12 (pinned by `backend/.python-version`), Flask 3.0.0, PyTorch 2.6.0+cpu, OpenCV 4.11.0.86, and Ultralytics 8.4.190. Frontend versions are declared in `frontend/package.json` and pinned by `frontend/package-lock.json` (React 19.2.5 and Vite 8.0.10 among them).

### Backend

1. Create a Python 3.12 virtual environment from the backend directory:

   ```powershell
   cd backend
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   ```

2. Install production dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

   For development and tests, install production dependencies plus test dependencies:

   ```powershell
   python -m pip install -r requirements-dev.txt
   ```

3. Configure `MONGODB_URI` and, optionally, `DATABASE_NAME` in a local `backend/.env` file. See `backend/.env.example` for the variable names. Do not commit credentials.
4. Ensure the YOLO weights file is available at `backend/yolov8n.pt`.
5. If LSTM predictions are required, ensure the trained PyTorch model and matching scaler are available at `backend/models/traffic_predictor.pth` and `backend/models/traffic_scaler.pkl`.
   Local development uses these same paths. The application does not download model files during startup.
6. Start the Flask application from the backend directory:

   ```powershell
   python app.py
   ```

   The direct-script startup initializes four workers and a controller thread. MongoDB connectivity is needed for logging and database-backed analytics; LSTM predictions additionally require PyTorch, the model/scaler artifacts, and at least 12 usable records for that road.

### Railway backend

Configure the Railway service with:

- Root Directory: `/backend`
- Build command: `python provision_model_artifacts.py` (Railpack installs production dependencies from `requirements.txt`.)
- Start command: `gunicorn --config gunicorn.conf.py wsgi:app`
- Deploy apt packages: set `RAILPACK_DEPLOY_APT_PACKAGES` to `libgl1 libglib2.0-0 libsm6 libxext6 libxrender1` for the current `opencv-python` dependency.

Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_MODEL_EMAIL`, and `SUPABASE_MODEL_PASSWORD` as Railway variables for the build so the provisioning command can authenticate and download the verified artifacts. Keep these values in Railway, not in Git. Configure `MONGODB_URI`, optional `DATABASE_NAME`, and `CORS_ALLOWED_ORIGINS` as runtime variables; use the exact deployed frontend origin for CORS. Railway provides `PORT`, which Gunicorn uses through `gunicorn.conf.py`.

The YOLO artifact is mandatory and checksum-verified during provisioning. The LSTM model and scaler are provisioned as an optional pair; if either is unavailable or invalid, prediction continues using the existing fallback. Python 3.12 is selected by `backend/.python-version`. Set the root directory and commands in Railway service settings; this repository does not include Railway config-as-code.

### Render backend

- Root Directory: `backend`
- Build command: `pip install -r requirements.txt && python provision_model_artifacts.py`
- Start command: `gunicorn --config gunicorn.conf.py wsgi:app`

Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_MODEL_EMAIL`, and `SUPABASE_MODEL_PASSWORD` as Render environment secrets for the build. Do not commit their values. The provisioning step requires a verified YOLO artifact and treats the LSTM model and scaler as an optional pair. Render uses the Python version in `backend/.python-version`; production installs omit pytest, while the development requirements file includes all production dependencies and pytest.

### Frontend

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

The frontend API layer accepts `VITE_API_BASE_URL` as its backend base URL. Set it to the Flask server address when the default is unsuitable. The Vite development server uses port 5173; Flask uses port 5000.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Basic Flask process health response. Does not verify MongoDB, model, or worker health. |
| `POST` | `/upload` | Accepts optional multipart files named `road1`, `road2`, `road3`, and `road4`. |
| `GET` | `/dashboard` | Returns current software signal state and road summaries. |
| `GET` | `/analytics/history` | Returns stored history; supports optional `start_date` and `end_date`. |
| `GET` | `/analytics/today` | Returns a daily summary and chart data. |
| `GET` | `/analytics/weekly` | Returns a weekly summary and chart data. |
| `GET` | `/analytics/monthly` | Returns a monthly summary and chart data. |
| `GET` | `/reports/pdf?range=today` | Downloads a PDF report (`today`, `weekly`, or `monthly`). |
| `GET` | `/reports/csv?range=today` | Downloads a CSV report (`today`, `weekly`, or `monthly`). |

The upload limit is 2 GB per request. Video files are saved under the backend upload directory. The upload response confirms that files were saved; video processing is asynchronous.

## LSTM prediction

The PyTorch model in `backend/prediction/lstm_model.py` uses an LSTM layer with 64 units, a 32-unit ReLU dense layer, and a single regression output. Its seven features, in order, are vehicle count, waiting time, recommended green time, encoded density level, hour, day of week, and day of month. Training defaults to a 12-record input sequence, 10 epochs, batch size 16, Adam, and MSE loss; MAE is also recorded. Training and validation are split chronologically within each road, and the MinMaxScaler is fit on training rows only. Validation MAE/RMSE are reported in vehicle-count units.

The target is the **next recorded vehicle count** for that road. Record intervals vary, so this is not a fixed-time-horizon forecast. Training saves `traffic_predictor.pth` and its matching `traffic_scaler.pkl` in `backend/models/`. The prior Keras model and scaler are not converted or used by the PyTorch runtime.

The repository includes utilities to generate and import a **synthetic** historical dataset. Such generated records are not real traffic observations and must not be presented as real-world experimental data.

## Known limitations

- Inputs are uploaded video files; RTSP/IP-camera/CCTV and live-device capture are not implemented.
- Counts are detections in sampled frames, not unique vehicle tracks or deduplicated traffic-flow counts. There is no object tracking.
- YOLO confidence and image-size settings are not explicitly configured in this project.
- There is no independent prediction test set. The MongoDB history includes records matching the project's synthetic CSV generator, while other records lack a source marker; do not treat the whole collection as verified real-world traffic.
- Historical intervals are irregular and include duplicates and long gaps. Conflicting feature records at the same timestamp are omitted from training; identical duplicates are collapsed. Predictions target the next recorded row, not a fixed duration.
- The controller has no emergency-vehicle or pedestrian priority, fairness guarantee, clearance phase, or physical signal actuation.
- The dashboard displays current road counts and status; prediction output is not presented on its road cards. The upload success message confirms receipt, not completion of all background inference.
- Analytics aggregate logged snapshots. Summed vehicle counts should not be interpreted as unique vehicles or validated traffic throughput.

These limitations should be addressed and evaluated before making claims about detection accuracy, prediction accuracy, waiting-time reduction, or congestion improvement.

## Development and tests

Run the frontend checks from `frontend/`:

```powershell
npm run lint
npm run build
```

Install the backend development/test dependencies from `backend/` before running tests:

```powershell
python -m pip install -r requirements-dev.txt
```

Run backend tests from `backend/`:

```powershell
python -m pytest
```

The existing tests cover selected analytics, report, prediction-helper, and synthetic-dataset behavior. The CI workflow runs frontend lint/build and Python byte-compilation; it does not currently run the backend test suite or evaluate model/detection performance.

## Future work

Potential next steps include real-world labeled data collection, road-separated and leakage-free model evaluation, object tracking, live camera ingestion, explicit fairness and pedestrian/emergency policies, safe signal-clearance phases, and integration with a traffic-signal simulator or hardware.
