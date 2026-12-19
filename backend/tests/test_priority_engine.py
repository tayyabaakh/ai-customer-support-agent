import pytest

from app.models.enums import TicketPriority
from app.schemas.classification import (
    ClassificationResult,
    TicketCategory,
    TicketIntent,
    TicketSentiment,
    TicketUrgency,
)
from app.services.priority_engine import (
    UnsupportedTicketUrgencyError,
    calculate_ticket_priority,
)


def make_classification(
    urgency: TicketUrgency,
    *,
    sentiment: TicketSentiment = TicketSentiment.NEUTRAL,
    confidence: float = 0.8,
    suggested_action: str = "Review the ticket.",
) -> ClassificationResult:
    return ClassificationResult(
        intent=TicketIntent.GENERAL_INQUIRY,
        category=TicketCategory.GENERAL,
        sentiment=sentiment,
        urgency=urgency,
        confidence=confidence,
        extracted_entities=[],
        reasoning_summary="Test classification.",
        suggested_action=suggested_action,
    )


@pytest.mark.parametrize(
    ("urgency", "expected_priority"),
    [
        (TicketUrgency.CRITICAL, TicketPriority.URGENT),
        (TicketUrgency.HIGH, TicketPriority.HIGH),
        (TicketUrgency.MEDIUM, TicketPriority.MEDIUM),
        (TicketUrgency.LOW, TicketPriority.LOW),
    ],
)
def test_maps_urgency_to_existing_ticket_priority(
    urgency: TicketUrgency,
    expected_priority: TicketPriority,
) -> None:
    result = calculate_ticket_priority(make_classification(urgency))

    assert result is expected_priority


def test_negative_sentiment_does_not_increase_priority() -> None:
    neutral = make_classification(TicketUrgency.LOW)
    negative = neutral.model_copy(update={"sentiment": TicketSentiment.NEGATIVE})

    assert calculate_ticket_priority(negative) is calculate_ticket_priority(neutral)
    assert calculate_ticket_priority(negative) is TicketPriority.LOW


def test_positive_sentiment_does_not_decrease_priority() -> None:
    neutral = make_classification(TicketUrgency.HIGH)
    positive = neutral.model_copy(update={"sentiment": TicketSentiment.POSITIVE})

    assert calculate_ticket_priority(positive) is calculate_ticket_priority(neutral)
    assert calculate_ticket_priority(positive) is TicketPriority.HIGH


def test_confidence_does_not_change_priority() -> None:
    low_confidence = make_classification(TicketUrgency.MEDIUM, confidence=0.1)
    high_confidence = low_confidence.model_copy(update={"confidence": 1.0})

    assert calculate_ticket_priority(low_confidence) is TicketPriority.MEDIUM
    assert calculate_ticket_priority(high_confidence) is TicketPriority.MEDIUM


def test_suggested_action_does_not_change_priority() -> None:
    first = make_classification(
        TicketUrgency.HIGH,
        suggested_action="Review the order.",
    )
    second = first.model_copy(
        update={"suggested_action": "Escalate immediately to a supervisor."}
    )

    assert calculate_ticket_priority(first) is TicketPriority.HIGH
    assert calculate_ticket_priority(second) is TicketPriority.HIGH


def test_calculation_does_not_mutate_classification() -> None:
    classification = make_classification(TicketUrgency.CRITICAL)
    original = classification.model_dump()

    calculate_ticket_priority(classification)

    assert classification.model_dump() == original


def test_unsupported_urgency_raises_explicit_error() -> None:
    classification_data = make_classification(TicketUrgency.LOW).model_dump()
    classification_data["urgency"] = "unrecognized"
    classification = ClassificationResult.model_construct(**classification_data)

    with pytest.raises(UnsupportedTicketUrgencyError, match="unrecognized"):
        calculate_ticket_priority(classification)
