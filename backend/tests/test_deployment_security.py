import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as flask_app
import database


class DeploymentSecurityTests(unittest.TestCase):
    def test_tls_invalid_certificate_setting_defaults_to_false_and_honors_env(self):
        self.assertFalse(
            database._read_bool_env(
                "MONGODB_TLS_ALLOW_INVALID_CERTS",
                default=False,
                environ={},
            )
        )
        self.assertTrue(
            database._read_bool_env(
                "MONGODB_TLS_ALLOW_INVALID_CERTS",
                default=False,
                environ={"MONGODB_TLS_ALLOW_INVALID_CERTS": "true"},
            )
        )
        self.assertFalse(
            database._read_bool_env(
                "MONGODB_TLS_ALLOW_INVALID_CERTS",
                default=False,
                environ={"MONGODB_TLS_ALLOW_INVALID_CERTS": "false"},
            )
        )

    def test_cors_defaults_to_local_origins_and_accepts_explicit_origins(self):
        self.assertEqual(
            flask_app._cors_origins_from_environment({}),
            list(flask_app.LOCAL_CORS_ORIGINS),
        )
        self.assertEqual(
            flask_app._cors_origins_from_environment(
                {"CORS_ALLOWED_ORIGINS": "https://traffic.example, https://admin.example"}
            ),
            ["https://traffic.example", "https://admin.example"],
        )

    def test_cors_rejects_wildcards_and_applies_only_configured_origins(self):
        with self.assertRaises(ValueError):
            flask_app._cors_origins_from_environment({"CORS_ALLOWED_ORIGINS": "*"})

        test_app = Flask(__name__)
        flask_app._configure_cors(
            test_app,
            {"CORS_ALLOWED_ORIGINS": "https://traffic.example"},
        )

        @test_app.route("/ping")
        def ping():
            return "ok"

        client = test_app.test_client()
        allowed = client.get("/ping", headers={"Origin": "https://traffic.example"})
        blocked = client.get("/ping", headers={"Origin": "https://other.example"})

        self.assertEqual(
            allowed.headers.get("Access-Control-Allow-Origin"),
            "https://traffic.example",
        )
        self.assertIsNone(blocked.headers.get("Access-Control-Allow-Origin"))

    def test_upload_size_is_configurable_and_has_a_bounded_default(self):
        self.assertEqual(
            flask_app._max_upload_size_bytes({}),
            512 * 1024 * 1024,
        )
        self.assertEqual(
            flask_app._max_upload_size_bytes({"MAX_UPLOAD_SIZE_MB": "128"}),
            128 * 1024 * 1024,
        )
        with self.assertRaises(ValueError):
            flask_app._max_upload_size_bytes({"MAX_UPLOAD_SIZE_MB": "0"})

    def test_upload_rejects_unsupported_extensions_without_saving(self):
        previous_upload_folder = flask_app.app.config["UPLOAD_FOLDER"]
        with tempfile.TemporaryDirectory() as upload_folder:
            flask_app.app.config["UPLOAD_FOLDER"] = upload_folder
            try:
                response = flask_app.app.test_client().post(
                    "/upload",
                    data={"road1": (io.BytesIO(b"not a video"), "payload.exe")},
                    content_type="multipart/form-data",
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(Path(upload_folder).iterdir()), [])
            finally:
                flask_app.app.config["UPLOAD_FOLDER"] = previous_upload_folder

    def test_supported_uploads_with_duplicate_names_get_distinct_paths(self):
        previous_upload_folder = flask_app.app.config["UPLOAD_FOLDER"]
        with tempfile.TemporaryDirectory() as upload_folder:
            flask_app.app.config["UPLOAD_FOLDER"] = upload_folder
            try:
                response = flask_app.app.test_client().post(
                    "/upload",
                    data={
                        "road1": (io.BytesIO(b"first video"), "same.MP4"),
                        "road2": (io.BytesIO(b"second video"), "same.MP4"),
                    },
                    content_type="multipart/form-data",
                )
                self.assertEqual(response.status_code, 200)
                saved_paths = response.get_json()["files"]
                first_path = Path(saved_paths["road1"])
                second_path = Path(saved_paths["road2"])
                self.assertNotEqual(first_path, second_path)
                self.assertEqual(first_path.read_bytes(), b"first video")
                self.assertEqual(second_path.read_bytes(), b"second video")
            finally:
                flask_app.app.config["UPLOAD_FOLDER"] = previous_upload_folder


if __name__ == "__main__":
    unittest.main()
