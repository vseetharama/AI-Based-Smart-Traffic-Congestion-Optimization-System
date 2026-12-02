"""Provision verified model artifacts from private Supabase Storage."""

from __future__ import annotations

import http.client
import hashlib
import hmac
import json
import logging
import os
import tempfile
import threading
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)

from model_artifacts import (
    ARTIFACT_LAYOUT,
    BACKEND_DIR,
    MANIFEST_PATH,
    ArtifactVerificationError,
    load_artifact_manifest,
    sha256_file,
    verify_artifact_file,
)


LOGGER = logging.getLogger("model_artifact_provisioning")
REQUEST_TIMEOUT_SECONDS = 30
DOWNLOAD_CHUNK_BYTES = 64 * 1024
MAX_AUTH_RESPONSE_BYTES = 1024 * 1024
PAIR_INSTALL_LOCK = threading.Lock()
SUPABASE_ENVIRONMENT_VARIABLES = (
    "SUPABASE_URL",
    "SUPABASE_PUBLISHABLE_KEY",
    "SUPABASE_MODEL_EMAIL",
    "SUPABASE_MODEL_PASSWORD",
)


class ProvisioningError(RuntimeError):
    """Raised for safe-to-report model provisioning failures."""


class _RejectRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


def _make_opener():
    return build_opener(_RejectRedirectHandler())


def _safe_unlink(path, description):
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        LOGGER.error("Could not clean up %s.", description)
        return False
    return True


def _rollback_installed_targets(installed_targets):
    rollback_failed = False
    for target in installed_targets:
        removed = False
        for _attempt in range(3):
            try:
                target.unlink(missing_ok=True)
                removed = True
                break
            except OSError:
                continue
        if not removed:
            rollback_failed = True
            LOGGER.error("Could not roll back newly installed LSTM artifact.")
    return not rollback_failed


def _supabase_base_url(environment):
    configured_url = environment.get("SUPABASE_URL", "").strip()
    parsed_url = urlsplit(configured_url)
    if (
        parsed_url.scheme != "https"
        or not parsed_url.hostname
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.path not in ("", "/")
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise ProvisioningError("SUPABASE_URL must be an HTTPS project URL.")
    try:
        parsed_url.port
    except ValueError:
        raise ProvisioningError("SUPABASE_URL contains an invalid port.") from None
    return configured_url.rstrip("/")


def _credentials_configured(environment):
    return all(environment.get(name, "").strip() for name in SUPABASE_ENVIRONMENT_VARIABLES)


def _open_request(opener, request):
    try:
        return opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS)
    except HTTPError as error:
        error.close()
        raise ProvisioningError(
            f"Supabase request failed with HTTP status {error.code}."
        ) from None
    except (URLError, TimeoutError, OSError):
        raise ProvisioningError("Supabase request failed due to a network or TLS error.") from None


def _authenticate(environment, opener):
    base_url = _supabase_base_url(environment)
    if not _credentials_configured(environment):
        raise ProvisioningError("Supabase provisioning credentials are incomplete.")

    credentials = json.dumps({
        "email": environment["SUPABASE_MODEL_EMAIL"],
        "password": environment["SUPABASE_MODEL_PASSWORD"],
    }).encode("utf-8")
    request = Request(
        f"{base_url}/auth/v1/token?grant_type=password",
        data=credentials,
        headers={
            "apikey": environment["SUPABASE_PUBLISHABLE_KEY"],
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with _open_request(opener, request) as response:
            response_body = response.read(MAX_AUTH_RESPONSE_BYTES + 1)
    except ProvisioningError:
        raise
    except (http.client.HTTPException, OSError, URLError, TimeoutError):
        raise ProvisioningError("Supabase authentication response could not be read.") from None

    if len(response_body) > MAX_AUTH_RESPONSE_BYTES:
        raise ProvisioningError("Supabase authentication response is invalid.")
    try:
        access_token = json.loads(response_body).get("access_token")
    except (json.JSONDecodeError, AttributeError):
        raise ProvisioningError("Supabase authentication response is invalid.") from None
    if not isinstance(access_token, str) or not access_token:
        raise ProvisioningError("Supabase authentication response did not contain an access token.")
    return base_url, access_token


def _download_to_temporary_file(
    opener,
    base_url,
    publishable_key,
    access_token,
    bucket,
    artifact,
    target_path,
):
    target_path.parent.mkdir(parents=True, exist_ok=True)
    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix=".model-artifact-",
        suffix=".tmp",
        dir=target_path.parent,
    )
    temporary_path = Path(temporary_name)
    descriptor_open = True
    completed = False
    request_url = (
        f"{base_url}/storage/v1/object/{quote(bucket, safe='')}/"
        f"{quote(artifact['object_path'], safe='/')}"
    )
    request = Request(
        request_url,
        headers={
            "apikey": publishable_key,
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/octet-stream",
        },
        method="GET",
    )

    try:
        response = _open_request(opener, request)
        digest = hashlib.sha256()
        with response:
            output = os.fdopen(file_descriptor, "wb")
            descriptor_open = False
            with output:
                while True:
                    chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    digest.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())

        if not hmac.compare_digest(
            digest.hexdigest(),
            artifact["sha256"].lower(),
        ):
            raise ProvisioningError(
                f"Checksum verification failed for {artifact['target_path']}."
            )
        completed = True
        return temporary_path
    except ProvisioningError:
        raise
    except (http.client.HTTPException, OSError, URLError, TimeoutError):
        raise ProvisioningError(
            f"Could not download or write {artifact['target_path']}."
        ) from None
    finally:
        if descriptor_open:
            try:
                os.close(file_descriptor)
            except OSError:
                pass
        if not completed:
            _safe_unlink(temporary_path, "a temporary model artifact")


def _existing_target_is_valid(target_path, artifact_name, expected_sha256):
    if not target_path.exists() and not target_path.is_symlink():
        return False
    try:
        verify_artifact_file(target_path, expected_sha256, artifact_name)
    except ArtifactVerificationError as error:
        raise ProvisioningError(
            f"Existing {artifact_name} artifact is invalid; refusing to overwrite it."
        ) from None
    return True


def _install_without_overwrite(temporary_path, target_path, artifact_name):
    if target_path.exists() or target_path.is_symlink():
        raise ProvisioningError(
            f"{artifact_name} target appeared during provisioning; refusing to overwrite it."
        )
    try:
        os.link(temporary_path, target_path)
    except FileExistsError:
        raise ProvisioningError(
            f"{artifact_name} target already exists; refusing to overwrite it."
        ) from None
    except OSError:
        raise ProvisioningError(f"Could not atomically install {artifact_name}.") from None
    return target_path


def _provision_lstm_pair(
    manifest,
    root_dir,
    environment,
    opener,
    base_url,
    access_token,
):
    artifacts = manifest["artifacts"]
    pair_names = ("lstm_model", "lstm_scaler")
    targets = {
        name: root_dir / artifacts[name]["target_path"]
        for name in pair_names
    }
    valid_existing = {}

    with PAIR_INSTALL_LOCK:
        for name in pair_names:
            try:
                valid_existing[name] = _existing_target_is_valid(
                    targets[name],
                    name,
                    artifacts[name]["sha256"],
                )
            except ProvisioningError:
                LOGGER.warning("Optional LSTM artifact pair is invalid; using prediction fallback.")
                return False

        existing_count = sum(valid_existing.values())
        if existing_count == 2:
            return True
        if existing_count == 1:
            LOGGER.warning("Optional LSTM artifact pair is partial; using prediction fallback.")
            return False

        missing_names = [name for name in pair_names if not valid_existing[name]]
        if not missing_names:
            return True
        if not _credentials_configured(environment):
            LOGGER.warning("Optional LSTM artifacts are unavailable; using prediction fallback.")
            return False

        if access_token is None:
            try:
                base_url, access_token = _authenticate(environment, opener)
            except ProvisioningError:
                LOGGER.warning("Optional LSTM artifacts could not be authenticated; using prediction fallback.")
                return False

        staged_files = {}
        installed_targets = []
        try:
            try:
                for name in missing_names:
                    staged_files[name] = _download_to_temporary_file(
                        opener,
                        base_url,
                        environment["SUPABASE_PUBLISHABLE_KEY"],
                        access_token,
                        manifest["bucket"],
                        artifacts[name],
                        targets[name],
                    )
            except (
                ProvisioningError,
                http.client.HTTPException,
                OSError,
                URLError,
                TimeoutError,
            ):
                for staged_path in staged_files.values():
                    _safe_unlink(staged_path, "a staged optional LSTM artifact")
                LOGGER.warning(
                    "Optional LSTM artifact pair failed verification or download; using prediction fallback."
                )
                return False

            for name in missing_names:
                target_path = targets[name]
                # Recheck both target state and existence immediately before each link.
                if target_path.exists() or target_path.is_symlink():
                    LOGGER.warning(
                        "Optional LSTM artifact pair target appeared concurrently; using prediction fallback."
                    )
                    raise ProvisioningError("LSTM pair target race detected.")

                installed_target = _install_without_overwrite(
                    staged_files[name],
                    target_path,
                    name,
                )
                installed_targets.append(installed_target)  # Track immediately after the link.
        except (ProvisioningError, OSError):
            _rollback_installed_targets(installed_targets)
            LOGGER.warning("Optional LSTM artifact pair could not be installed; using prediction fallback.")
            return False
        finally:
            for temporary_path in staged_files.values():
                _safe_unlink(temporary_path, "a temporary optional LSTM artifact")

        return True


def provision_model_artifacts(
    environment=None,
    opener=None,
    root_dir: Path = BACKEND_DIR,
    manifest_path: Path = MANIFEST_PATH,
):
    environment = os.environ if environment is None else environment
    root_dir = Path(root_dir).resolve()
    manifest = load_artifact_manifest(Path(manifest_path))
    opener = _make_opener() if opener is None else opener
    artifacts = manifest["artifacts"]
    yolo_artifact = artifacts["yolo"]
    yolo_target = root_dir / yolo_artifact["target_path"]
    access_token = None
    base_url = None

    try:
        yolo_is_valid = _existing_target_is_valid(
            yolo_target,
            "YOLO",
            yolo_artifact["sha256"],
        )
    except ProvisioningError:
        raise

    if not yolo_is_valid:
        if not _credentials_configured(environment):
            raise ProvisioningError("Required Supabase provisioning credentials are incomplete.")
        base_url, access_token = _authenticate(environment, opener)
        temporary_path = _download_to_temporary_file(
            opener,
            base_url,
            environment["SUPABASE_PUBLISHABLE_KEY"],
            access_token,
            manifest["bucket"],
            yolo_artifact,
            yolo_target,
        )
        try:
            _install_without_overwrite(temporary_path, yolo_target, "YOLO")
        finally:
            _safe_unlink(temporary_path, "a temporary YOLO artifact")

    _provision_lstm_pair(
        manifest,
        root_dir,
        environment,
        opener,
        base_url,
        access_token,
    )


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        provision_model_artifacts()
    except (ArtifactVerificationError, ProvisioningError) as error:
        LOGGER.error("%s", error)
        return 1
    LOGGER.info("Required YOLO artifact is verified; optional LSTM provisioning is complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
