from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

_DEFAULT_DB = Path(__file__).resolve().parents[1] / "workspace.sqlite3"


@dataclass(frozen=True)
class Settings:
    database_url: str
    origin: str
    secure_cookies: bool
    smtp_host: str
    smtp_port: int
    smtp_sender: str
    smtp_user: str
    smtp_password: str
    smtp_mode: str
    allow_legacy_local_api: bool
    embedded_worker: bool

    @classmethod
    def from_env(cls) -> Settings:
        def enabled(name: str, default: str = "0") -> bool:
            return os.getenv(name, default).lower() in {"1", "true", "yes"}

        database_url = os.getenv("TL_WORKSPACE_DATABASE_URL", f"sqlite:///{_DEFAULT_DB.as_posix()}")
        if database_url.startswith("postgresql://"):
            database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        origin = os.getenv("TL_WORKSPACE_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
        parsed = urlsplit(origin)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.path or parsed.query or parsed.fragment or parsed.username is not None):
            raise ValueError("TL_WORKSPACE_ORIGIN must be a single HTTP or HTTPS origin.")
        return cls(
            database_url=database_url,
            origin=origin,
            secure_cookies=parsed.scheme == "https" or enabled("TL_WORKSPACE_SECURE_COOKIES"),
            smtp_host=os.getenv("TL_WORKSPACE_SMTP_HOST", ""),
            smtp_port=int(os.getenv("TL_WORKSPACE_SMTP_PORT", "587")),
            smtp_sender=os.getenv("TL_WORKSPACE_SMTP_FROM", ""),
            smtp_user=os.getenv("TL_WORKSPACE_SMTP_USER", ""),
            smtp_password=os.getenv("TL_WORKSPACE_SMTP_PASSWORD", ""),
            smtp_mode=os.getenv("TL_WORKSPACE_SMTP_MODE", "starttls"),
            allow_legacy_local_api=enabled("TL_LEGACY_LOCAL_API"),
            embedded_worker=enabled("TL_WORKSPACE_EMBEDDED_WORKER", "1" if database_url.startswith("sqlite") else "0"),
        )
