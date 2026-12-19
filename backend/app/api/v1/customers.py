from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.dependencies.database import get_db
from app.dependencies.integration_auth import (
    N8nIntegrationPrincipal,
    get_n8n_integration,
)
from app.models import Customer
from app.schemas.customer import CustomerResolveRequest, CustomerResolveResponse

router = APIRouter(
    prefix="/customers",
    tags=["Customers"],
)
DbSession = Annotated[Session, Depends(get_db)]
IntegrationPrincipal = Annotated[
    N8nIntegrationPrincipal,
    Depends(get_n8n_integration),
]


def _find_customer_id(db: Session, email: str) -> int | None:
    return db.scalar(
        select(Customer.id).where(func.lower(Customer.email) == email)
    )


@router.post(
    "/resolve",
    response_model=CustomerResolveResponse,
    summary="Resolve a website customer",
    description=(
        "Creates or resolves a customer for website intake. Returns only the "
        "internal customer ID."
    ),
)
def resolve_customer(
    payload: CustomerResolveRequest,
    _principal: IntegrationPrincipal,
    db: DbSession,
) -> CustomerResolveResponse:
    normalized_email = payload.normalized_email()

    dialect_name = db.get_bind().dialect.name
    if dialect_name in {"postgresql", "sqlite"}:
        dialect_insert = (
            postgresql_insert
            if dialect_name == "postgresql"
            else sqlite_insert
        )
        statement = (
            dialect_insert(Customer)
            .values(
                full_name=payload.full_name,
                email=normalized_email,
                phone=payload.phone,
            )
            .on_conflict_do_nothing(
                index_elements=[func.lower(Customer.email)]
            )
            .returning(Customer.id)
        )
        try:
            customer_id = db.execute(statement).scalar_one_or_none()
            if customer_id is None:
                customer_id = _find_customer_id(db, normalized_email)
            if customer_id is None:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Customer resolution is unavailable.",
                )
            db.commit()
            return CustomerResolveResponse(customer_id=customer_id)
        except HTTPException:
            raise
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Customer resolution is unavailable.",
            ) from None

    customer = Customer(
        full_name=payload.full_name,
        email=normalized_email,
        phone=payload.phone,
    )
    db.add(customer)
    try:
        db.commit()
        db.refresh(customer)
        return CustomerResolveResponse(customer_id=customer.id)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Customer resolution is unavailable.",
        ) from None
