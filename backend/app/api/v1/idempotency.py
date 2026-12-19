from collections.abc import Mapping
from typing import Annotated

from fastapi import Header, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.dependencies.integration_auth import N8nIntegrationPrincipal
from app.models import IdempotencyRecord
from app.services.idempotency import (
    IdempotencyConflictError,
    IdempotencyRecordUnavailableError,
    InvalidIdempotencyKeyError,
    claim_idempotency_record,
    fingerprint_request,
)

IdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key"),
]


def claim_request_idempotency(
    db: Session,
    principal: object,
    key: str | None,
    *,
    operation: str,
    resource_scope: str,
    payload: Mapping[str, object],
) -> tuple[IdempotencyRecord | None, bool]:
    if not isinstance(principal, N8nIntegrationPrincipal):
        return None, False

    try:
        return claim_idempotency_record(
            db,
            operation=operation,
            resource_scope=resource_scope,
            key=key,
            request_hash=fingerprint_request(payload),
        )
    except InvalidIdempotencyKeyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A valid Idempotency-Key header is required.",
        ) from None
    except IdempotencyConflictError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key was already used with a different request.",
        ) from None
    except IdempotencyRecordUnavailableError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Idempotency service is unavailable.",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Idempotency service is unavailable.",
        ) from None


def mark_idempotency_result(
    record: IdempotencyRecord | None,
    *,
    result_type: str,
    result_id: int,
) -> None:
    if record is None:
        return
    record.result_type = result_type
    record.result_id = result_id
