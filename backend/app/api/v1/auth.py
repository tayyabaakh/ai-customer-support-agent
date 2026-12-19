from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.dependencies.auth import CurrentUser
from app.dependencies.database import get_db
from app.models import User
from app.schemas.auth import (
    AccessTokenResponse,
    AuthenticatedUserResponse,
    LoginRequest,
)
from app.security.passwords import verify_password
from app.security.tokens import (
    AccessTokenConfigurationError,
    create_access_token,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])
DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/login",
    response_model=AccessTokenResponse,
    summary="Authenticate an internal staff user",
)
def login(
    payload: LoginRequest,
    db: DbSession,
) -> AccessTokenResponse:
    try:
        user = db.scalar(
            select(User).where(
                func.lower(User.email) == str(payload.email).strip().lower()
            )
        )
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is unavailable.",
        ) from None

    password = payload.password.get_secret_value()
    password_valid = verify_password(
        password,
        user.password_hash if user is not None else None,
    )
    if user is None or not user.is_active or not password_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        token = create_access_token(user.id)
    except AccessTokenConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is unavailable.",
        ) from None

    return AccessTokenResponse(
        access_token=token,
        expires_in=settings.jwt_access_token_expire_minutes * 60,
    )


@router.get(
    "/me",
    response_model=AuthenticatedUserResponse,
    summary="Get the authenticated staff user",
)
def get_me(current_user: CurrentUser) -> User:
    return current_user
