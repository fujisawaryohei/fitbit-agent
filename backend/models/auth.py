import secrets
from datetime import UTC, datetime, timedelta


class CsrfState:
    def __init__(self, value: str, created_at: datetime) -> None:
        self.value = value
        self.created_at = created_at

    @classmethod
    def generate(cls) -> "CsrfState":
        return cls(value=secrets.token_urlsafe(), created_at=datetime.now(UTC))

    def is_expired(self, ttl_seconds: int = 600) -> bool:
        return datetime.now(UTC) > self.created_at + timedelta(seconds=ttl_seconds)
