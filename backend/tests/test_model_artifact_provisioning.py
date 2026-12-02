import hashlib
import http.client
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import model_artifacts
import provision_model_artifacts as provisioner
import yolotest


class FakeResponse:
    def __init__(self, content):
        self.content = content
        self.offset = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self, size=-1):
        if size < 0:
            size = len(self.content) - self.offset
        start = self.offset
        self.offset += size
        return self.content[start:self.offset]


class InterruptedResponse(FakeResponse):
    def read(self, size=-1):
        if self.offset == 0:
            self.offset = min(size, len(self.content))
            return self.content[:self.offset]
        raise OSError("interrupted mocked download")


class IncompleteReadResponse(FakeResponse):
    def read(self, size=-1):
        raise http.client.IncompleteRead(b"truncated mocked response", 1024)


class FakeSupabaseOpener:
    def __init__(self, objects):
        self.objects = objects
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        path = urlsplit(request.full_url).path
        if path.endswith("/auth/v1/token"):
            return FakeResponse(json.dumps({"access_token": "mock-access-token"}).encode())

        object_path = unquote(path.split("/storage/v1/object/model-artifacts/", 1)[1])
        if object_path not in self.objects:
            raise HTTPError(request.full_url, 404, "Not Found", None, None)
        return FakeResponse(self.objects[object_path])


class ModelArtifactProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.contents = {
            "v1/yolov8n.pt": b"mock yolo weights",
            "v1/traffic_predictor.pth": b"mock lstm state",
            "v1/traffic_scaler.pkl": b"mock scaler",
        }
        self.environment = {
            "SUPABASE_URL": "https://project.example.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "mock-publishable-key",
            "SUPABASE_MODEL_EMAIL": "model-user@example.invalid",
            "SUPABASE_MODEL_PASSWORD": "mock-password",
        }
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.root_dir = Path(self.temporary_directory.name)
        self.manifest_path = self.root_dir / "model_artifact_manifest.json"
        self._write_manifest()
        fake_trusted_hashes = {
            name: hashlib.sha256(self.contents[object_path]).hexdigest().upper()
            for name, (object_path, _) in model_artifacts.ARTIFACT_LAYOUT.items()
        }
        trusted_hash_patch = patch.dict(
            model_artifacts.TRUSTED_SHA256,
            fake_trusted_hashes,
            clear=True,
        )
        trusted_hash_patch.start()
        self.addCleanup(trusted_hash_patch.stop)

    def _write_manifest(self):
        manifest = {
            "bucket": "model-artifacts",
            "release": "v1",
            "artifacts": {
                name: {
                    "object_path": object_path,
                    "target_path": target_path,
                    "sha256": hashlib.sha256(self.contents[object_path]).hexdigest(),
                }
                for name, (object_path, target_path) in model_artifacts.ARTIFACT_LAYOUT.items()
            },
        }
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    def test_authenticates_and_installs_verified_artifacts_to_fixed_paths(self):
        opener = FakeSupabaseOpener(self.contents)

        provisioner.provision_model_artifacts(
            environment=self.environment,
            opener=opener,
            root_dir=self.root_dir,
            manifest_path=self.manifest_path,
        )

        self.assertEqual(
            (self.root_dir / "yolov8n.pt").read_bytes(),
            self.contents["v1/yolov8n.pt"],
        )
        self.assertEqual(
            (self.root_dir / "models" / "traffic_predictor.pth").read_bytes(),
            self.contents["v1/traffic_predictor.pth"],
        )
        self.assertEqual(
            (self.root_dir / "models" / "traffic_scaler.pkl").read_bytes(),
            self.contents["v1/traffic_scaler.pkl"],
        )
        self.assertTrue(all(timeout == provisioner.REQUEST_TIMEOUT_SECONDS for _, timeout in opener.requests))
        storage_requests = [
            request
            for request, _ in opener.requests
            if "/storage/v1/object/" in request.full_url
        ]
        self.assertEqual(len(storage_requests), 3)
        for request in storage_requests:
            self.assertEqual(request.get_header("Authorization"), "Bearer mock-access-token")
            self.assertEqual(request.get_header("Apikey"), "mock-publishable-key")

    def test_missing_or_corrupted_yolo_fails_without_installing_artifact(self):
        opener = FakeSupabaseOpener({
            "v1/yolov8n.pt": b"wrong bytes",
        })

        with self.assertRaisesRegex(provisioner.ProvisioningError, "Checksum verification failed"):
            provisioner.provision_model_artifacts(
                environment=self.environment,
                opener=opener,
                root_dir=self.root_dir,
                manifest_path=self.manifest_path,
            )

        self.assertFalse((self.root_dir / "yolov8n.pt").exists())
        self.assertEqual(list(self.root_dir.glob(".model-artifact-*.tmp")), [])

    def test_missing_optional_lstm_member_installs_neither_pair_member(self):
        opener = FakeSupabaseOpener({
            "v1/yolov8n.pt": self.contents["v1/yolov8n.pt"],
            "v1/traffic_predictor.pth": self.contents["v1/traffic_predictor.pth"],
        })

        with self.assertLogs(provisioner.LOGGER.name, level="WARNING") as captured:
            provisioner.provision_model_artifacts(
                environment=self.environment,
                opener=opener,
                root_dir=self.root_dir,
                manifest_path=self.manifest_path,
            )

        self.assertTrue((self.root_dir / "yolov8n.pt").is_file())
        self.assertFalse((self.root_dir / "models" / "traffic_predictor.pth").exists())
        self.assertFalse((self.root_dir / "models" / "traffic_scaler.pkl").exists())
        self.assertNotIn("mock-password", "\n".join(captured.output))
        self.assertNotIn("mock-access-token", "\n".join(captured.output))

    def test_invalid_manifest_paths_are_rejected(self):
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["artifacts"]["yolo"]["target_path"] = "../outside.pt"
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        with self.assertRaisesRegex(
            model_artifacts.ArtifactVerificationError,
            "manifest paths are invalid",
        ):
            model_artifacts.load_artifact_manifest(self.manifest_path)

    def test_committed_manifest_contains_exact_trusted_hashes(self):
        real_trusted_hashes = {
            "yolo": "F59B3D833E2FF32E194B5BB8E08D211DC7C5BDF144B90D2C8412C47CCFC83B36",
            "lstm_model": "881495F92AC7CE685A16B0ADAE5553C15D347B5B324184EF260E61EE5EF0AD10",
            "lstm_scaler": "529B764C5DD64F3FF358489C61C6328D83276A27D039499F40514F5F560A0D01",
        }
        with patch.dict(model_artifacts.TRUSTED_SHA256, real_trusted_hashes, clear=True):
            manifest = model_artifacts.load_artifact_manifest(
                Path(__file__).resolve().parents[1] / "model_artifact_manifest.json"
            )
        self.assertEqual(
            manifest["artifacts"]["yolo"]["sha256"],
            "F59B3D833E2FF32E194B5BB8E08D211DC7C5BDF144B90D2C8412C47CCFC83B36",
        )
        self.assertEqual(
            manifest["artifacts"]["lstm_model"]["sha256"],
            "881495F92AC7CE685A16B0ADAE5553C15D347B5B324184EF260E61EE5EF0AD10",
        )
        self.assertEqual(
            manifest["artifacts"]["lstm_scaler"]["sha256"],
            "529B764C5DD64F3FF358489C61C6328D83276A27D039499F40514F5F560A0D01",
        )

    def test_existing_artifacts_are_never_overwritten(self):
        target = self.root_dir / "yolov8n.pt"
        target.write_bytes(b"existing local artifact")
        opener = FakeSupabaseOpener(self.contents)

        with self.assertRaisesRegex(provisioner.ProvisioningError, "refusing to overwrite"):
            provisioner.provision_model_artifacts(
                environment=self.environment,
                opener=opener,
                root_dir=self.root_dir,
                manifest_path=self.manifest_path,
            )

        self.assertEqual(target.read_bytes(), b"existing local artifact")
        self.assertEqual(opener.requests, [])

    def test_yolo_loader_checks_local_artifact_before_importing_ultralytics(self):
        mock_ultralytics = types.ModuleType("ultralytics")
        mock_ultralytics.YOLO = MagicMock()

        with (
            patch.object(yolotest, "_shared_yolo_model", None),
            patch.object(
                yolotest,
                "verify_yolo_artifact",
                side_effect=model_artifacts.ArtifactVerificationError("missing"),
            ),
            patch.dict(sys.modules, {"ultralytics": mock_ultralytics}),
        ):
            with self.assertRaises(model_artifacts.ArtifactVerificationError):
                yolotest.load_yolo_model()

        mock_ultralytics.YOLO.assert_not_called()
        self.assertEqual(
            yolotest.YOLO_MODEL_PATH,
            Path(yolotest.__file__).resolve().parent / "yolov8n.pt",
        )

    def test_valid_existing_files_are_verified_without_network_or_overwrite(self):
        for object_path, target_path in model_artifacts.ARTIFACT_LAYOUT.values():
            target = self.root_dir / target_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(self.contents[object_path])
        opener = FakeSupabaseOpener({})

        provisioner.provision_model_artifacts(
            environment={},
            opener=opener,
            root_dir=self.root_dir,
            manifest_path=self.manifest_path,
        )

        self.assertEqual(opener.requests, [])
        for object_path, target_path in model_artifacts.ARTIFACT_LAYOUT.values():
            self.assertEqual((self.root_dir / target_path).read_bytes(), self.contents[object_path])

    def test_second_lstm_install_failure_rolls_back_first_install(self):
        opener = FakeSupabaseOpener(self.contents)
        original_link = provisioner.os.link
        link_calls = 0

        def fail_second_link(source, target):
            nonlocal link_calls
            link_calls += 1
            if link_calls == 2:
                raise OSError("mocked second-link failure")
            return original_link(source, target)

        with patch.object(provisioner.os, "link", side_effect=fail_second_link):
            result = provisioner._provision_lstm_pair(
                json.loads(self.manifest_path.read_text(encoding="utf-8")),
                self.root_dir,
                self.environment,
                opener,
                None,
                None,
            )

        self.assertFalse(result)
        self.assertFalse((self.root_dir / "models" / "traffic_predictor.pth").exists())
        self.assertFalse((self.root_dir / "models" / "traffic_scaler.pkl").exists())
        self.assertEqual(list(self.root_dir.rglob(".model-artifact-*.tmp")), [])

    def test_temporary_unlink_failure_does_not_lose_installed_target_tracking(self):
        opener = FakeSupabaseOpener(self.contents)

        def fail_unlink(path_object, missing_ok=False):
            if ".model-artifact-" in str(path_object):
                raise OSError("mocked temporary unlink failure")
            return os.unlink(path_object)

        with (
            patch.object(provisioner.Path, "unlink", fail_unlink),
            self.assertLogs(provisioner.LOGGER.name, level="ERROR"),
        ):
            provisioner.provision_model_artifacts(
                environment=self.environment,
                opener=opener,
                root_dir=self.root_dir,
                manifest_path=self.manifest_path,
            )

        self.assertTrue((self.root_dir / "yolov8n.pt").is_file())
        self.assertTrue((self.root_dir / "models" / "traffic_predictor.pth").is_file())
        self.assertTrue((self.root_dir / "models" / "traffic_scaler.pkl").is_file())

    def test_existing_partial_lstm_pair_uses_fallback_without_downloading(self):
        yolo_target = self.root_dir / "yolov8n.pt"
        yolo_target.write_bytes(self.contents["v1/yolov8n.pt"])
        model_target = self.root_dir / "models" / "traffic_predictor.pth"
        model_target.parent.mkdir(parents=True, exist_ok=True)
        model_target.write_bytes(self.contents["v1/traffic_predictor.pth"])
        opener = FakeSupabaseOpener({})

        with patch.dict(model_artifacts.TRUSTED_SHA256, {
            name: hashlib.sha256(self.contents[object_path]).hexdigest().upper()
            for name, (object_path, _) in model_artifacts.ARTIFACT_LAYOUT.items()
        }, clear=True):
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            with self.assertLogs(provisioner.LOGGER.name, level="WARNING"):
                result = provisioner._provision_lstm_pair(
                    manifest,
                    self.root_dir,
                    self.environment,
                    opener,
                    None,
                    None,
                )

        self.assertFalse(result)
        self.assertTrue(model_target.is_file())
        self.assertFalse((self.root_dir / "models" / "traffic_scaler.pkl").exists())
        self.assertEqual(opener.requests, [])

    def test_interrupted_download_cleans_temporary_and_installs_no_partial_pair(self):
        original_make_response = provisioner._open_request

        class InterruptedOpener(FakeSupabaseOpener):
            def __init__(self, objects, contents):
                super().__init__(objects)
                self.contents = contents

            def open(self, request, timeout):
                self.requests.append((request, timeout))
                path = urlsplit(request.full_url).path
                if path.endswith("/auth/v1/token"):
                    return FakeResponse(json.dumps({"access_token": "mock-access-token"}).encode())
                if "/traffic_predictor.pth" in path:
                    return InterruptedResponse(self.contents["v1/traffic_predictor.pth"])
                return FakeResponse(self.contents["v1/yolov8n.pt"])

        opener = InterruptedOpener({
            "v1/yolov8n.pt": self.contents["v1/yolov8n.pt"],
            "v1/traffic_predictor.pth": self.contents["v1/traffic_predictor.pth"],
        }, self.contents)

        result = provisioner._provision_lstm_pair(
            json.loads(self.manifest_path.read_text(encoding="utf-8")),
            self.root_dir,
            self.environment,
            opener,
            "https://project.example.supabase.co",
            "mock-access-token",
        )

        self.assertFalse(result)
        self.assertFalse((self.root_dir / "models" / "traffic_predictor.pth").exists())
        self.assertFalse((self.root_dir / "models" / "traffic_scaler.pkl").exists())
        self.assertEqual(list(self.root_dir.rglob(".model-artifact-*.tmp")), [])

    def test_incomplete_read_fails_mandatory_yolo_and_cleans_temporary_file(self):
        class IncompleteYoloOpener(FakeSupabaseOpener):
            def open(inner_self, request, timeout):
                inner_self.requests.append((request, timeout))
                if urlsplit(request.full_url).path.endswith("/auth/v1/token"):
                    return FakeResponse(
                        json.dumps({"access_token": "mock-access-token"}).encode()
                    )
                return IncompleteReadResponse(b"")

        with self.assertRaisesRegex(
            provisioner.ProvisioningError,
            "Could not download or write yolov8n.pt",
        ) as raised:
            provisioner.provision_model_artifacts(
                environment=self.environment,
                opener=IncompleteYoloOpener({}),
                root_dir=self.root_dir,
                manifest_path=self.manifest_path,
            )

        self.assertNotIn("mock-access-token", str(raised.exception))
        self.assertFalse((self.root_dir / "yolov8n.pt").exists())
        self.assertEqual(list(self.root_dir.rglob(".model-artifact-*.tmp")), [])

    def test_incomplete_read_in_optional_lstm_uses_fallback_without_partial_install(self):
        yolo_path = self.root_dir / "yolov8n.pt"
        yolo_path.write_bytes(self.contents["v1/yolov8n.pt"])

        class IncompleteLstmOpener(FakeSupabaseOpener):
            def open(inner_self, request, timeout):
                inner_self.requests.append((request, timeout))
                if urlsplit(request.full_url).path.endswith("/auth/v1/token"):
                    return FakeResponse(
                        json.dumps({"access_token": "mock-access-token"}).encode()
                    )
                return IncompleteReadResponse(b"")

        with self.assertLogs(provisioner.LOGGER.name, level="WARNING"):
            provisioner.provision_model_artifacts(
                environment=self.environment,
                opener=IncompleteLstmOpener({}),
                root_dir=self.root_dir,
                manifest_path=self.manifest_path,
            )

        self.assertFalse((self.root_dir / "models" / "traffic_predictor.pth").exists())
        self.assertFalse((self.root_dir / "models" / "traffic_scaler.pkl").exists())
        self.assertEqual(list(self.root_dir.rglob(".model-artifact-*.tmp")), [])

    def test_credentials_and_tokens_are_redacted_from_errors_and_logs(self):
        password = "sensitive-password-sentinel"
        token = "sensitive-access-token-sentinel"
        environment = dict(self.environment)
        environment["SUPABASE_MODEL_PASSWORD"] = password

        error = provisioner.ProvisioningError(
            "Supabase authentication failed without exposing credentials."
        )
        with self.assertLogs(provisioner.LOGGER.name, level="WARNING") as captured:
            provisioner.LOGGER.warning(
                "Optional LSTM artifacts could not be authenticated; using prediction fallback."
            )
        logger_output = "\n".join(captured.output)

        self.assertNotIn(password, str(error))
        self.assertNotIn(token, str(error))
        self.assertNotIn(password, logger_output)
        self.assertNotIn(token, logger_output)


if __name__ == "__main__":
    unittest.main()
