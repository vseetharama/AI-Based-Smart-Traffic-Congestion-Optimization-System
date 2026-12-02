"""Path and integrity helpers for deployed model artifacts."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
from pathlib import Path
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = BACKEND_DIR / "model_artifact_manifest.json"
ARTIFACT_LAYOUT = {
    "yolo": ("v1/yolov8n.pt", "yolov8n.pt"),
    "lstm_model": ("v1/traffic_predictor.pth", "models/traffic_predictor.pth"),
    "lstm_scaler": ("v1/traffic_scaler.pkl", "models/traffic_scaler.pkl"),
}
BUCKET_NAME = "model-artifacts"
RELEASE_NAME = "v1"
TRUSTED_SHA256 = {
    "yolo": "F59B3D833E2FF32E194B5BB8E08D211DC7C5BDF144B90D2C8412C47CCFC83B36",
    "lstm_model": "881495F92AC7CE685A16B0ADAE5553C15D347B5B324184EF260E61EE5EF0AD10",
    "lstm_scaler": "529B764C5DD64F3FF358489C61C6328D83276A27D039499F40514F5F560A0D01",
}
YOLO_LOADING_LOCK = threading.Lock()


class ArtifactVerificationError(RuntimeError):
    """Raised when an artifact is missing, unexpected, or has the wrong digest."""


def load_artifact_manifest(manifest_path: Path = MANIFEST_PATH) -> dict[str, Any]:
    try:
        with Path(manifest_path).open("r", encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
    except (OSError, json.JSONDecodeError):
        raise ArtifactVerificationError("Model artifact manifest is unavailable or invalid.") from None

    if not isinstance(manifest, dict):
        raise ArtifactVerificationError("Model artifact manifest is invalid.")
    if manifest.get("bucket") != BUCKET_NAME or manifest.get("release") != RELEASE_NAME:
        raise ArtifactVerificationError("Model artifact manifest bucket or release is invalid.")

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict) or set(artifacts) != set(ARTIFACT_LAYOUT):
        raise ArtifactVerificationError("Model artifact manifest entries are invalid.")

    for artifact_name, (expected_object_path, expected_target_path) in ARTIFACT_LAYOUT.items():
        entry = artifacts.get(artifact_name)
        if not isinstance(entry, dict):
            raise ArtifactVerificationError("Model artifact manifest entry is invalid.")
        if (
            entry.get("object_path") != expected_object_path
            or entry.get("target_path") != expected_target_path
        ):
            raise ArtifactVerificationError("Model artifact manifest paths are invalid.")
        digest = entry.get("sha256")
        if not isinstance(digest, str) or re.fullmatch(r"[A-Fa-f0-9]{64}", digest) is None:
            raise ArtifactVerificationError("Model artifact manifest checksum is invalid.")
        if not hmac.compare_digest(digest.upper(), TRUSTED_SHA256[artifact_name]):
            raise ArtifactVerificationError("Model artifact manifest checksum is not trusted.")

    return manifest


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as artifact_file:
        while chunk := artifact_file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify_artifact_file(path: Path, expected_sha256: str, artifact_name: str) -> Path:
    artifact_path = Path(path)
    if not artifact_path.is_file() or artifact_path.is_symlink():
        raise ArtifactVerificationError(f"{artifact_name} artifact is missing or invalid.")

    try:
        actual_sha256 = sha256_file(artifact_path)
    except OSError:
        raise ArtifactVerificationError(f"{artifact_name} artifact cannot be read.") from None

    if not hmac.compare_digest(actual_sha256, expected_sha256.lower()):
        raise ArtifactVerificationError(f"{artifact_name} artifact checksum does not match.")
    return artifact_path


def verify_yolo_artifact(
    path: Path | None = None,
    backend_dir: Path = BACKEND_DIR,
) -> Path:
    backend_root = Path(backend_dir).resolve()
    expected_path = backend_root / "yolov8n.pt"
    requested_path = expected_path if path is None else Path(path)
    if not requested_path.is_absolute():
        requested_path = backend_root / requested_path

    if requested_path.resolve() != expected_path.resolve():
        raise ArtifactVerificationError("Only the configured YOLO artifact path is allowed.")

    manifest = load_artifact_manifest(backend_root / MANIFEST_PATH.name)
    expected_sha256 = manifest["artifacts"]["yolo"]["sha256"]
    return verify_artifact_file(expected_path, expected_sha256, "YOLO")
