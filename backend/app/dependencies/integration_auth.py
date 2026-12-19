import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Header, HTTPException, status

from app.core.config import settings
from app.dependencies.auth import Credentials, DbSession, get_current_user
from app.models import User, UserRole

N8N_INTEGRATION_HEADER = "X-N8N-Integration-Key"
_MINIMUM_SECRET_BYTES = 32
_MAXIMUM_SECRET_BYTES = 4096

IntegrationKey = Annotated[
    str | None,
    Header(
        alias=N8N_INTEGRATION_HEADER,
        include_in_schema=False,
    ),
]


@dataclass(frozen=True)
class N8nIntegrationPrincipal:
    """Non-user identity for the narrowly scoped n8n integration."""


def _integration_authentication_required() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Integration authentication required.",
        headers={"WWW-Authenticate": "N8N-Integration"},
    )


def _configured_secret() -> bytes:
    secret = settings.n8n_integration_secret
    if secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Integration authentication is unavailable.",
        )

    value = secret.get_secret_value()
    encoded = value.encode("utf-8")
    if (
        len(encoded) < _MINIMUM_SECRET_BYTES
        or len(encoded) > _MAXIMUM_SECRET_BYTES
        or not value.strip()
        or value != value.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Integration authentication is unavailable.",
        )
    return encoded


def get_n8n_integration(
    integration_key: IntegrationKey = None,
) -> N8nIntegrationPrincipal:
    expected = _configured_secret()
    if integration_key is None:
        raise _integration_authentication_required()

    supplied = integration_key.encode("utf-8")
    if not hmac.compare_digest(supplied, expected):
        raise _integration_authentication_required()
    return N8nIntegrationPrincipal()


StaffOrIntegrationPrincipal = User | N8nIntegrationPrincipal


def require_staff_or_n8n_integration(
    credentials: Credentials,
    db: DbSession,
    integration_key: IntegrationKey = None,
) -> StaffOrIntegrationPrincipal:
    if integration_key is not None:
        return get_n8n_integration(integration_key)
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _integration_authentication_required()
    user = get_current_user(credentials, db)
    if user.role not in (UserRole.ADMIN, UserRole.SUPPORT_AGENT):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions.",
        )
    return user
