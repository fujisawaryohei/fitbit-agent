from datetime import UTC, datetime, timedelta

from pydantic import BaseModel


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str
    scope: str
    user_id: str

    def expires_at(self) -> datetime:
        return datetime.now(UTC) + timedelta(seconds=self.expires_in)


class AuthCallbackResponse(BaseModel):
    message: str = "Fitbit認証が完了しました"
    fitbit_user_id: str
    scope: str
