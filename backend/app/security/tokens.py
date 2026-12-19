from datetime import datetime, timedelta, timezone

import jwt
from jwt.exceptions import InvalidTokenError

from app.core.config import settings

_JWT_ALGORITHM = "HS256"
_MINIMUM_SECRET_BYTES = 32


class AccessTokenConfigurationError(RuntimeError):
    """Raised when access-token signing is not securely configured."""


class InvalidAccessTokenError(ValueError):
    """Raised when an access token is invalid or expired."""


def _signing_key() -> str:
    secret = settings.jwt_secret_key
    if secret is None:
        raise AccessTokenConfigurationError(
            "JWT signing is not configured."
        )
    key = secret.get_secret_value()
    if (
        len(key.encode("utf-8")) < _MINIMUM_SECRET_BYTES
        or not key.strip()
    ):
        raise AccessTokenConfigurationError(
            "JWT signing is not configured."
        )
    return key


def create_access_token(
    user_id: int,
    *,
    expires_delta: timedelta | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    expires_at = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.jwt_access_token_expire_minutes)
    )
    if expires_at <= now:
        raise ValueError("Access-token expiration must be in the future.")
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": expires_at,
        },
        _signing_key(),
        algorithm=_JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> int:
    try:
        claims = jwt.decode(
            token,
            _signing_key(),
            algorithms=[_JWT_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except AccessTokenConfigurationError:
        raise
    except InvalidTokenError:
        raise InvalidAccessTokenError("Access token is invalid.") from None

    subject = claims.get("sub")
    if (
        not isinstance(subject, str)
        or len(subject) > 19
        or not subject.isascii()
        or not subject.isdecimal()
        or int(subject) < 1
    ):
        raise InvalidAccessTokenError("Access token is invalid.")
    return int(subject)
