from typing import Final

from pydantic import BaseModel, ConfigDict, Field

IDENTIFIER_PATTERN: Final[str] = r"^[a-zA-Z0-9._-]{1,64}$"
MAX_BODY_LENGTH: Final[int] = 32_768
MAX_READ_LIMIT: Final[int] = 100
MAX_TIMEOUT_SECONDS: Final[int] = 300
DEFAULT_THREAD_ID: Final[str] = "default"
BROADCAST_RECIPIENT: Final[str] = "all"


class SendMessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    sender: str = Field(pattern=IDENTIFIER_PATTERN)
    recipient: str = Field(pattern=IDENTIFIER_PATTERN)
    body: str = Field(min_length=1, max_length=MAX_BODY_LENGTH)
    thread_id: str = Field(default=DEFAULT_THREAD_ID, pattern=IDENTIFIER_PATTERN)


class ReadMessagesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient: str = Field(pattern=IDENTIFIER_PATTERN)
    thread_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    unread_only: bool = True
    mark_as_read: bool = True
    after_id: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=MAX_READ_LIMIT)


class WaitForMessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient: str = Field(pattern=IDENTIFIER_PATTERN)
    thread_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    after_id: int = Field(default=0, ge=0)
    timeout_seconds: int = Field(default=30, ge=1, le=MAX_TIMEOUT_SECONDS)
    mark_as_read: bool = True
    limit: int = Field(default=20, ge=1, le=MAX_READ_LIMIT)


class BridgeMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    sender: str
    recipient: str
    thread_id: str
    body: str
    created_at: str
    read_at: str | None = None


class SendMessageResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool = True
    message_id: int
    sender: str
    recipient: str
    thread_id: str
    created_at: str


class ReadMessagesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool = True
    recipient: str
    count: int
    messages: list[BridgeMessage]


class WaitForMessageResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool = True
    recipient: str
    timed_out: bool
    count: int
    messages: list[BridgeMessage]


class ErrorResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool = False
    error_code: str
    message: str
    correlation_id: str
