from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    JSON,
    Text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Base,
    Customer,
    Ticket,
    TicketResponseDraft,
    TicketResponseDraftStatus,
)


def create_ticket(session: Session) -> Ticket:
    customer = Customer(
        full_name="Draft Test Customer",
        email="draft-test@example.com",
    )
    ticket = Ticket(
        ticket_number="T-DRAFT-100",
        customer=customer,
        subject="Refund request",
        description="The customer asks whether a purchase can be refunded.",
    )
    session.add(ticket)
    session.flush()
    return ticket


def make_draft(ticket: Ticket, **overrides: object) -> TicketResponseDraft:
    values: dict[str, object] = {
        "ticket": ticket,
        "response_text": "The refund policy allows requests within 14 days.",
        "status": TicketResponseDraftStatus.PENDING_APPROVAL,
        "answerable": True,
        "source_metadata": [
            {
                "document_id": 1,
                "document_name": "Refund policy",
                "original_filename": "refund-policy.pdf",
                "chunk_index": 0,
                "page_number": 2,
                "page_numbers": [2],
                "score": 0.91,
            }
        ],
    }
    values.update(overrides)
    return TicketResponseDraft(**values)


def test_draft_model_has_expected_persistent_fields_and_constraints() -> None:
    table = TicketResponseDraft.__table__

    assert Base.metadata.tables["ticket_response_drafts"] is table
    assert table.c.id.primary_key
    assert isinstance(table.c.id.type, Integer)
    assert isinstance(table.c.ticket_id.type, Integer)
    assert isinstance(table.c.response_text.type, Text)
    assert isinstance(table.c.status.type, Enum)
    assert table.c.status.type.enum_class is TicketResponseDraftStatus
    assert isinstance(table.c.answerable.type, Boolean)
    assert isinstance(table.c.source_metadata.type, JSON)
    assert isinstance(table.c.generated_at.type, DateTime)
    assert table.c.generated_at.type.timezone
    assert isinstance(table.c.approved_at.type, DateTime)
    assert table.c.approved_at.type.timezone
    assert isinstance(table.c.rejected_at.type, DateTime)
    assert table.c.rejected_at.type.timezone
    assert table.c.created_at.server_default is not None
    assert table.c.updated_at.server_default is not None
    assert {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    } == {
        "ck_ticket_response_drafts_status",
        "ck_ticket_response_drafts_lifecycle",
        "ck_ticket_response_drafts_rejection_reason_length",
    }

    foreign_key = next(iter(table.c.ticket_id.foreign_keys))
    assert isinstance(foreign_key, ForeignKey)
    assert foreign_key.target_fullname == "tickets.id"
    assert foreign_key.ondelete == "CASCADE"
    assert any(
        tuple(column.name for column in index.columns)
        == ("ticket_id", "created_at")
        for index in table.indexes
    )


def test_ticket_retains_multiple_response_drafts_and_cascades_on_delete(
    session_factory,
) -> None:
    with session_factory() as session:
        ticket = create_ticket(session)
        first = make_draft(ticket)
        second = make_draft(
            ticket,
            response_text="A second review draft.",
            answerable=False,
            source_metadata=[],
        )
        session.add_all([first, second])
        session.commit()

        assert len(ticket.response_drafts) == 2
        draft_ids = [first.id, second.id]
        session.delete(ticket)
        session.commit()
        assert all(
            session.get(TicketResponseDraft, draft_id) is None
            for draft_id in draft_ids
        )


def test_database_constraints_reject_inconsistent_draft_lifecycle(
    session_factory,
) -> None:
    with session_factory() as session:
        ticket = create_ticket(session)
        session.add(
            make_draft(
                ticket,
                status=TicketResponseDraftStatus.APPROVED,
            )
        )

        try:
            session.commit()
        except IntegrityError:
            session.rollback()
        else:
            raise AssertionError("An approved draft must have approved_at set.")
