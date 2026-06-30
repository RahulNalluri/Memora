from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class GmailOAuthConnectResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorization_url: str
    state: str
    expires_in_seconds: int = Field(gt=0)


class GmailOAuthCallbackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email_account_id: int = Field(gt=0)
    email_address: str
    provider: str = "gmail"
    token_persisted: bool
    message: str = (
        "Gmail account connected. Token persistence depends on local OAuth "
        "settings."
    )
