"""Pydantic v2 request/response models, modelled on ``contracts/openapi.json``."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .svg import validate_icon_svg
from .timeutils import HHMM_RE

PRIORITY_NAMES: dict[str, int] = {"min": 1, "low": 2, "default": 3, "high": 4, "urgent": 5}

MessageFormat = Literal["text", "markdown", "html", "code", "image", "auto"]


def normalize_priority(value: Any) -> int:
    """Convert a priority name or int into 1..5, raising ``ValueError`` otherwise."""
    if isinstance(value, bool):
        raise ValueError("priority must be 1-5 or one of min/low/default/high/urgent")
    if isinstance(value, str):
        key = value.strip().lower()
        if key in PRIORITY_NAMES:
            return PRIORITY_NAMES[key]
        if key.isdigit():
            number = int(key)
            if 1 <= number <= 5:
                return number
        raise ValueError("priority must be 1-5 or one of min/low/default/high/urgent")
    if isinstance(value, int) and 1 <= value <= 5:
        return value
    raise ValueError("priority must be 1-5 or one of min/low/default/high/urgent")


def is_http_url(value: str) -> bool:
    """True when ``value`` is an absolute http/https URL with a host."""
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


# --------------------------------------------------------------------------- auth


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str


class TokenResponse(BaseModel):
    token: str
    user: UserOut


class PairRequest(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")
    device_name: str = Field(default="", max_length=64)


class PairingCodeOut(BaseModel):
    code: str
    expires_at: str


class MeOut(BaseModel):
    id: int
    username: str
    server_version: str
    ws_path: str = "/api/v1/ws"


class PasswordChangeRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8)


# --------------------------------------------------------------------------- sources


class SourceOut(BaseModel):
    id: int
    slug: str
    name: str
    icon: str
    icon_svg: str | None = None
    color: str
    default_priority: int = Field(ge=1, le=5)
    enabled: bool
    token_prefix: str
    created_at: str


class SourceListOut(BaseModel):
    items: list[SourceOut]


class SourceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")
    icon: str = Field(default="📣", max_length=8)
    icon_svg: str | None = Field(default=None, max_length=4096)
    color: str = Field(default="#3B82F6", pattern=r"^#[0-9A-Fa-f]{6}$")
    default_priority: int = 3

    @field_validator("default_priority", mode="before")
    @classmethod
    def _normalize_default_priority(cls, value: Any) -> int:
        if value is None:
            return 3
        return normalize_priority(value)

    @field_validator("icon")
    @classmethod
    def _check_icon(cls, value: str) -> str:
        if not value:
            raise ValueError("icon must not be empty")
        return value

    @field_validator("icon_svg")
    @classmethod
    def _check_icon_svg(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        return validate_icon_svg(stripped)


class SourceUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    icon: str | None = Field(default=None, max_length=8)
    icon_svg: str | None = Field(default=None, max_length=4096)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    default_priority: int | None = None
    enabled: bool | None = None

    @field_validator("default_priority", mode="before")
    @classmethod
    def _normalize_default_priority(cls, value: Any) -> int | None:
        if value is None:
            return None
        return normalize_priority(value)

    @field_validator("icon")
    @classmethod
    def _check_icon(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("icon must not be empty")
        return value

    @field_validator("icon_svg")
    @classmethod
    def _check_icon_svg(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        return validate_icon_svg(stripped)


class SourceWithToken(BaseModel):
    source: SourceOut
    token: str


class RotateTokenResponse(BaseModel):
    token: str
    token_prefix: str


class SourcePing(BaseModel):
    ok: bool = True
    source: SourceOut


# --------------------------------------------------------------------------- api keys


class ApiKeyOut(BaseModel):
    id: int
    name: str
    key_prefix: str
    created_at: str
    last_used_at: str | None = None


class ApiKeyListOut(BaseModel):
    items: list[ApiKeyOut]


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("name must not be blank")
        return value.strip()


class ApiKeyWithKey(BaseModel):
    api_key: ApiKeyOut
    key: str


# --------------------------------------------------------------------------- notify


class ActionModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: Literal["copy", "open"]
    label: str = Field(max_length=20)
    value: str = Field(max_length=1024)

    @model_validator(mode="after")
    def _validate_open_url(self) -> "ActionModel":
        if self.type == "open" and not is_http_url(self.value):
            raise ValueError("open action value must be an http/https URL")
        return self


class NotifyRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    body: str | None = None
    format: MessageFormat = "text"
    priority: int | None = None
    tags: list[Annotated[str, Field(max_length=24)]] | None = Field(default=None, max_length=10)
    code: str | None = Field(default=None, max_length=256)
    actions: list[ActionModel] | None = Field(default=None, max_length=3)
    click_url: str | None = Field(default=None, max_length=2048)
    dedup_key: str | None = Field(default=None, max_length=64)
    source: str | None = Field(default=None, max_length=32)
    source_name: str | None = Field(default=None, max_length=40)
    source_icon_svg: str | None = Field(default=None, max_length=4096)
    source_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    ttl_seconds: int | None = Field(default=None, ge=60, le=2_592_000)
    remind_at: str | None = None
    remind_after_seconds: int | None = Field(default=None, ge=1, le=2_592_000)
    remind_time: str | None = None

    @field_validator("priority", mode="before")
    @classmethod
    def _normalize_priority(cls, value: Any) -> int | None:
        if value is None:
            return None
        return normalize_priority(value)

    @field_validator("click_url")
    @classmethod
    def _check_click_url(cls, value: str | None) -> str | None:
        if value is not None and not is_http_url(value):
            raise ValueError("click_url must be an http/https URL")
        return value

    @field_validator("source_name")
    @classmethod
    def _normalize_source_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("source_color", mode="before")
    @classmethod
    def _normalize_source_color(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("source_icon_svg")
    @classmethod
    def _check_source_icon_svg(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        return validate_icon_svg(stripped)

    @field_validator("remind_time")
    @classmethod
    def _check_remind_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not HHMM_RE.match(value):
            raise ValueError("remind_time must be HH:MM")
        return value

    @model_validator(mode="after")
    def _require_title_or_body(self) -> "NotifyRequest":
        if not (self.title or "").strip() and not (self.body or "").strip():
            raise ValueError("title and body cannot both be empty")
        return self

    @model_validator(mode="after")
    def _mutually_exclusive_remind(self) -> "NotifyRequest":
        provided = sum(1 for v in (self.remind_at, self.remind_after_seconds, self.remind_time) if v is not None)
        if provided > 1:
            raise ValueError("remind_at, remind_after_seconds and remind_time are mutually exclusive")
        return self


class NotifyResponse(BaseModel):
    id: str
    seq: int
    created_at: str
    updated_at: str
    updated: bool
    notify_at: str


class NtfyJsonBody(BaseModel):
    title: str | None = None
    message: str
    priority: int | str | None = None
    tags: list[str] | None = None
    click: str | None = None
    markdown: bool = False


class NtfyResponse(BaseModel):
    id: str
    time: int
    event: str = "message"
    topic: str
    title: str = ""
    message: str = ""
    priority: int = 3
    tags: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- messages


class MessageSource(BaseModel):
    id: int
    slug: str
    name: str
    icon: str
    icon_svg: str | None = None
    color: str


class MessageOut(BaseModel):
    id: str
    seq: int
    source: MessageSource
    title: str
    body: str
    format: MessageFormat
    priority: int = Field(ge=1, le=5)
    tags: list[str]
    actions: list[ActionModel]
    click_url: str | None = None
    code: str | None = None
    created_at: str
    updated_at: str
    expires_at: str | None = None
    read_at: str | None = None
    notify_at: str | None = None
    notified_at: str | None = None


class MessageListOut(BaseModel):
    items: list[MessageOut]
    has_more: bool
    latest_seq: int


class ReadState(BaseModel):
    id: str
    read_at: str | None = None


class ReadAllRequest(BaseModel):
    source_id: int | None = None


class ReadAllResponse(BaseModel):
    updated: int


class HealthOut(BaseModel):
    status: str = "ok"
    version: str
    time: str


# --------------------------------------------------------------------------- user settings


class QuietHoursOut(BaseModel):
    enabled: bool
    start: str
    end: str
    timezone: str


class SettingsResponse(BaseModel):
    quiet_hours: QuietHoursOut


class QuietHoursPatch(BaseModel):
    enabled: bool | None = None
    start: str | None = None
    end: str | None = None
    timezone: str | None = None

    @field_validator("start", "end")
    @classmethod
    def _check_hhmm(cls, value: str | None) -> str | None:
        if value is not None and not HHMM_RE.match(value):
            raise ValueError("time must be HH:MM")
        return value


class SettingsPatchRequest(BaseModel):
    quiet_hours: QuietHoursPatch
