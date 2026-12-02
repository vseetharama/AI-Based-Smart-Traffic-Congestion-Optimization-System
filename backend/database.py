import os
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from urllib.parse import urlparse

from dotenv import load_dotenv
from pymongo import MongoClient

logger = logging.getLogger(__name__)
load_dotenv(Path(__file__).resolve().parent / ".env")

MONGODB_URI = os.getenv("MONGODB_URI", "").strip()
DATABASE_NAME = os.getenv("DATABASE_NAME", "traffic_system").strip()
MONGODB_TLS = os.getenv("MONGODB_TLS", "true").strip().lower() not in {"false", "0", "no"}


def _read_bool_env(name, default, environ=None):
    environment = os.environ if environ is None else environ
    value = environment.get(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no"}:
        return False
    raise ValueError(f"{name} must be set to true or false.")


MONGODB_TLS_ALLOW_INVALID_CERTS = _read_bool_env(
    "MONGODB_TLS_ALLOW_INVALID_CERTS",
    default=False,
)

_client: Optional[MongoClient] = None
_database = None
_connection_lock = threading.Lock()


def _uri_summary(uri: str) -> str:
    """Return a sanitized URI summary without exposing credentials."""
    if not uri:
        return "not configured"
    parsed = urlparse(uri)
    host = parsed.hostname or "unknown-host"
    port = parsed.port or (27017 if parsed.scheme == "mongodb" else "default")
    return f"{parsed.scheme or 'mongodb'}://{host}:{port}"


def get_database():
    """Create and return a reusable MongoDB database connection."""
    global _client, _database

    if _database is not None:
        return _database

    with _connection_lock:
        if _database is not None:
            return _database

        if not MONGODB_URI:
            raise ValueError(
                "MONGODB_URI is not configured. Please set it in the backend .env file."
            )

        client = None
        try:
            client_kwargs = {
                "serverSelectionTimeoutMS": 5000,
                "tls": MONGODB_TLS,
                "retryWrites": True,
                "appName": "traffic-system-backend",
            }
            if MONGODB_TLS_ALLOW_INVALID_CERTS:
                client_kwargs["tlsAllowInvalidCertificates"] = True
            client = MongoClient(MONGODB_URI, **client_kwargs)
            database = client[DATABASE_NAME]
            client.admin.command("ping")
        except Exception as exc:
            if client is not None:
                client.close()
            logger.warning("MongoDB initialization failed (%s)", type(exc).__name__)
            raise

        _client = client
        _database = database
        logger.info(
            "MongoDB connected to %s via %s",
            DATABASE_NAME,
            _uri_summary(MONGODB_URI),
        )
        return _database


def list_collections():
    """Return a list of collections in the configured database."""
    db = get_database()
    return db.list_collection_names()


def get_database_name() -> str:
    """Return the configured database name."""
    return DATABASE_NAME


def close_connection():
    """Close an active MongoDB client connection."""
    global _client, _database
    with _connection_lock:
        if _client is not None:
            _client.close()
            _client = None
            _database = None


def insert_verification_document():
    """Insert a single verification document into the configured collection."""
    db = get_database()
    collection = db["traffic_logs"]
    document = {
        "type": "connection_test",
        "message": "MongoDB Connected Successfully",
        "created_at": datetime.now(timezone.utc),
    }
    result = collection.insert_one(document)
    print("Database connected")
    print("Collection ready")
    print("Test document inserted successfully")
    return result.inserted_id
