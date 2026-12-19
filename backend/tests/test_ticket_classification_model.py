import pytest
from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, JSON, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    Base,
    Customer,
    Ticket,
    TicketClassification,
    TicketPriority,
)


def create_ticket(session: Session) -> Ticket:
    customer = Customer(
        full_name="Classification Test Customer",
        email="classification-test@example.com",
    )
    ticket = Ticket(
        ticket_number="TC-1001",
        customer=customer,
        subject="Classification test",
        description="A ticket used to test classification history.",
    )
    session.add(ticket)
    session.flush()
    return ticket


def create_classification(
    ticket: Ticket,
    **overrides: object,
) -> TicketClassification:
    values: dict[str, object] = {
        "ticket": ticket,
        "intent": "general_inquiry",
        "category": "general",
        "sentiment": "neutral",
        "urgency": "low",
        "priority": TicketPriority.LOW,
        "confidence": 0.75,
        "reasoning_summary": "The customer asks a general question.",
        "suggested_action": "Review and respond to the question.",
        "model_name": "gemini-test",
        "prompt_version": "v1",
    }
    values.update(overrides)
    return TicketClassification(**values)


def test_model_is_registered_with_expected_table_columns() -> None:
    table = TicketClassification.__table__

    assert Base.metadata.tables["ticket_classifications"] is table
    assert table.name == "ticket_classifications"
    assert table.c.id.primary_key
    assert isinstance(table.c.id.type, Integer)
    assert isinstance(table.c.ticket_id.type, Integer)
    assert isinstance(table.c.intent.type, String)
    assert isinstance(table.c.category.type, String)
    assert isinstance(table.c.sentiment.type, String)
    assert isinstance(table.c.urgency.type, String)
    assert isinstance(table.c.priority.type, Enum)
    assert table.c.priority.type.enum_class is TicketPriority
    assert isinstance(table.c.confidence.type, Float)
    assert isinstance(table.c.extracted_entities.type, JSON)
    assert table.c.extracted_entities.nullable is False
    assert callable(table.c.extracted_entities.default.arg)
    assert isinstance(table.c.reasoning_summary.type, String)
    assert table.c.reasoning_summary.type.length == 300
    assert table.c.suggested_action.type.length == 500
    assert table.c.model_name.type.length == 100
    assert table.c.prompt_version.type.length == 50
    assert isinstance(table.c.created_at.type, DateTime)
    assert table.c.created_at.type.timezone
    assert table.c.created_at.server_default is not None
    assert "updated_at" not in table.c

    foreign_key = next(iter(table.c.ticket_id.foreign_keys))
    assert isinstance(foreign_key, ForeignKey)
    assert foreign_key.target_fullname == "tickets.id"
    assert foreign_key.ondelete == "CASCADE"
    assert any(
        tuple(column.name for column in index.columns) == ("ticket_id", "created_at")
        for index in table.indexes
    )


def test_ticket_has_multiple_classification_history_records(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        ticket = create_ticket(session)
        first = create_classification(ticket, priority=TicketPriority.LOW)
        second = create_classification(
            ticket,
            priority=TicketPriority.HIGH,
            confidence=0.95,
        )
        session.add_all([first, second])
        session.commit()

        session.expire(ticket, ["classifications"])
        assert len(ticket.classifications) == 2
        assert {record.priority for record in ticket.classifications} == {
            TicketPriority.LOW,
            TicketPriority.HIGH,
        }
        assert all(record.ticket_id == ticket.id for record in ticket.classifications)

        classification_ids = [first.id, second.id]
        session.delete(ticket)
        session.commit()
        assert all(
            session.get(TicketClassification, classification_id) is None
            for classification_id in classification_ids
        )


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_confidence_database_constraint_rejects_out_of_range_values(
    session_factory: sessionmaker[Session],
    confidence: float,
) -> None:
    with session_factory() as session:
        ticket = create_ticket(session)
        session.add(create_classification(ticket, confidence=confidence))

        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("intent", "unsupported_intent"),
        ("category", "unsupported_category"),
        ("sentiment", "unsupported_sentiment"),
        ("urgency", "unsupported_urgency"),
    ],
)
def test_classification_enum_constraints_reject_unknown_values(
    session_factory: sessionmaker[Session],
    field: str,
    invalid_value: str,
) -> None:
    with session_factory() as session:
        ticket = create_ticket(session)
        session.add(create_classification(ticket, **{field: invalid_value}))

        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.parametrize("priority", list(TicketPriority))
def test_existing_ticket_priority_values_are_supported(
    session_factory: sessionmaker[Session],
    priority: TicketPriority,
) -> None:
    with session_factory() as session:
        ticket = create_ticket(session)
        classification = create_classification(ticket, priority=priority)
        session.add(classification)
        session.commit()

        stored = session.scalar(
            select(TicketClassification).where(
                TicketClassification.id == classification.id
            )
        )
        assert stored is not None
        assert stored.priority is priority


def test_extracted_entities_are_stored_as_json_with_empty_list_default(
    session_factory: sessionmaker[Session],
) -> None:
    entities = [
        {"name": "order_id", "value": "ORD-100"},
        {"name": "product", "value": "desk lamp"},
    ]
    with session_factory() as session:
        ticket = create_ticket(session)
        empty_classification = create_classification(ticket)
        populated_classification = create_classification(
            ticket,
            extracted_entities=entities,
        )
        session.add_all([empty_classification, populated_classification])
        session.commit()
        session.refresh(empty_classification)
        session.refresh(populated_classification)

        assert empty_classification.extracted_entities == []
        assert populated_classification.extracted_entities == entities
