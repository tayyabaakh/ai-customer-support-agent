import hashlib
import json
import re
from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import IdempotencyRecord

MAX_IDEMPOTENCY_KEY_LENGTH = 128
_IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class InvalidIdempotencyKeyError(ValueError):
    """Raised when an integration idempotency key is invalid."""


class IdempotencyConflictError(ValueError):
    """Raised when a key is reused for a different request."""


class IdempotencyRecordUnavailableError(RuntimeError):
    """Raised when a persisted idempotency result cannot be replayed."""


def validate_idempotency_key(key: str | None) -> str:
    if (
        key is None
        or len(key) > MAX_IDEMPOTENCY_KEY_LENGTH
        or _IDEMPOTENCY_KEY_PATTERN.fullmatch(key) is None
    ):
        raise InvalidIdempotencyKeyError(
            "A valid Idempotency-Key header is required."
        )
    return key


def fingerprint_request(payload: Mapping[str, object]) -> str:
    canonical_payload = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()


def claim_idempotency_record(
    db: Session,
    *,
    operation: str,
    resource_scope: str,
    key: str | None,
    request_hash: str,
) -> tuple[IdempotencyRecord, bool]:
    validated_key = validate_idempotency_key(key)
    key_hash = hashlib.sha256(validated_key.encode("ascii")).hexdigest()
    query = select(IdempotencyRecord).where(
        IdempotencyRecord.operation == operation,
        IdempotencyRecord.resource_scope == resource_scope,
        IdempotencyRecord.key_hash == key_hash,
    )
    dialect_name = db.get_bind().dialect.name

    if dialect_name in {"postgresql", "sqlite"}:
        dialect_insert = (
            postgresql_insert
            if dialect_name == "postgresql"
            else sqlite_insert
        )
        statement = (
            dialect_insert(IdempotencyRecord)
            .values(
                operation=operation,
                resource_scope=resource_scope,
                key_hash=key_hash,
                request_hash=request_hash,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    IdempotencyRecord.operation,
                    IdempotencyRecord.resource_scope,
                    IdempotencyRecord.key_hash,
                ]
            )
            .returning(IdempotencyRecord.id)
        )
        inserted_id = db.execute(statement).scalar_one_or_none()
        if inserted_id is not None:
            record = db.get(IdempotencyRecord, inserted_id)
            if record is None:
                raise IdempotencyRecordUnavailableError(
                    "Idempotency record could not be loaded."
                )
            return record, False
        existing = db.scalar(query)
        if existing is None:
            raise IdempotencyRecordUnavailableError(
                "Idempotency record could not be loaded."
            )
        return _validate_existing_record(existing, request_hash), True

    existing = db.scalar(query)
    if existing is not None:
        return _validate_existing_record(existing, request_hash), True

    record = IdempotencyRecord(
        operation=operation,
        resource_scope=resource_scope,
        key_hash=key_hash,
        request_hash=request_hash,
    )
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(query)
        if existing is None:
            raise IdempotencyRecordUnavailableError(
                "Idempotency record could not be loaded."
            ) from None
        return _validate_existing_record(existing, request_hash), True
    return record, False


def _validate_existing_record(
    record: IdempotencyRecord,
    request_hash: str,
) -> IdempotencyRecord:
    if record.request_hash != request_hash:
        raise IdempotencyConflictError(
            "Idempotency-Key was already used with a different request."
        )
    if record.result_type is None or record.result_id is None:
        raise IdempotencyRecordUnavailableError(
            "The original idempotent result is unavailable."
        )
    return record
