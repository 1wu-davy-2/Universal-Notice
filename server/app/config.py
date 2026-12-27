"""Runtime settings, loaded from environment variables (contract §7)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env_str(name: str, default: str) -> str:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip()


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


@dataclass
class Settings:
    """Server settings.

    Every field has a default so tests can build ``Settings(data_dir=..., admin_password=...)``
    directly; ``Settings.from_env()`` maps the ``UNOTIFY_*`` environment variables.
    """

    data_dir: str = "./data"
    db_path: str = ""
    admin_username: str = "admin"
    admin_password: str = ""
    retention_days: int = 30
    max_body_bytes: int = 65536
    rate_limit_per_min: int = 60
    pairing_ttl_seconds: int = 300
    ws_ping_seconds: int = 25
    static_dir: str = "app/static"
    cors_origins: str = "*"
    public_base_url: str = ""
    # Session requests allowed per minute per IP (contract §3.6).
    session_rate_limit_per_min: int = 300
    # Failed logins allowed per minute per IP (contract §3.1 / §3.6).
    login_max_failures_per_min: int = 5
    # Scheduler tick interval for releasing scheduled messages (seconds).
    scheduler_interval_seconds: int = 1

    def __post_init__(self) -> None:
        if not self.db_path:
            self.db_path = os.path.join(self.data_dir, "unotify.db")

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        return origins or ["*"]

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = _env_str("UNOTIFY_DATA_DIR", "./data") or "./data"
        db_path = _env_str("UNOTIFY_DB_PATH", "")
        return cls(
            data_dir=data_dir,
            db_path=db_path or os.path.join(data_dir, "unotify.db"),
            admin_username=_env_str("UNOTIFY_ADMIN_USERNAME", "admin") or "admin",
            admin_password=os.environ.get("UNOTIFY_ADMIN_PASSWORD", ""),
            retention_days=_env_int("UNOTIFY_RETENTION_DAYS", 30),
            max_body_bytes=_env_int("UNOTIFY_MAX_BODY_BYTES", 65536),
            rate_limit_per_min=_env_int("UNOTIFY_RATE_LIMIT_PER_MIN", 60),
            pairing_ttl_seconds=_env_int("UNOTIFY_PAIRING_TTL_SECONDS", 300),
            ws_ping_seconds=_env_int("UNOTIFY_WS_PING_SECONDS", 25),
            static_dir=_env_str("UNOTIFY_STATIC_DIR", "app/static") or "app/static",
            cors_origins=_env_str("UNOTIFY_CORS_ORIGINS", "*") or "*",
            public_base_url=_env_str("UNOTIFY_PUBLIC_BASE_URL", ""),
            scheduler_interval_seconds=_env_int("UNOTIFY_SCHEDULER_INTERVAL_SECONDS", 1),
        )
