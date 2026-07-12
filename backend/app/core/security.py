from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from jose import JWTError, jwt

from backend.app.core.config import Settings


class AccessTokenError(Exception):
    pass


class InvalidAccessTokenError(AccessTokenError):
    pass


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: int
    role: str
    expires_at: datetime
    token_id: str


class JWTService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def create_access_token(
        self,
        *,
        user_id: int,
        role: str,
        now: datetime | None = None,
    ) -> tuple[str, datetime]:
        issued_at = self._aware_utc(
            now or datetime.now(UTC)
        ).replace(microsecond=0)
        expires_at = issued_at + timedelta(
            minutes=self.settings.jwt_access_token_minutes
        )
        payload = {
            "sub": str(user_id),
            "role": role,
            "type": "access",
            "iss": self.settings.jwt_issuer,
            "aud": self.settings.jwt_audience,
            "iat": issued_at,
            "nbf": issued_at,
            "exp": expires_at,
            "jti": str(uuid4()),
        }
        token = jwt.encode(
            payload,
            self.settings.jwt_secret_key,
            algorithm=self.settings.jwt_algorithm,
        )
        return token, expires_at

    def decode_access_token(self, token: str) -> AccessTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self.settings.jwt_secret_key,
                algorithms=[self.settings.jwt_algorithm],
                issuer=self.settings.jwt_issuer,
                audience=self.settings.jwt_audience,
                options={"require_exp": True, "require_sub": True},
            )
            if payload.get("type") != "access":
                raise InvalidAccessTokenError(
                    "Token is not an access token."
                )

            user_id = int(payload["sub"])
            if user_id < 1:
                raise ValueError

            role = str(payload.get("role", "")).strip().lower()
            token_id = str(payload.get("jti", "")).strip()
            expires_at = datetime.fromtimestamp(
                float(payload["exp"]),
                tz=UTC,
            )
        except InvalidAccessTokenError:
            raise
        except (JWTError, KeyError, TypeError, ValueError) as error:
            raise InvalidAccessTokenError(
                "Access token is invalid or expired."
            ) from error

        if not role or not token_id:
            raise InvalidAccessTokenError(
                "Access token is missing required claims."
            )

        return AccessTokenClaims(
            user_id=user_id,
            role=role,
            expires_at=expires_at,
            token_id=token_id,
        )

    @staticmethod
    def _aware_utc(value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("JWT timestamps must be timezone-aware.")
        return value.astimezone(UTC)
