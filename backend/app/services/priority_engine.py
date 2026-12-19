from app.models.enums import TicketPriority
from app.schemas.classification import ClassificationResult, TicketUrgency

_URGENCY_TO_PRIORITY = {
    TicketUrgency.CRITICAL: TicketPriority.URGENT,
    TicketUrgency.HIGH: TicketPriority.HIGH,
    TicketUrgency.MEDIUM: TicketPriority.MEDIUM,
    TicketUrgency.LOW: TicketPriority.LOW,
}


class UnsupportedTicketUrgencyError(ValueError):
    """Raised when classification urgency has no configured priority mapping."""


def calculate_ticket_priority(
    classification: ClassificationResult,
) -> TicketPriority:
    try:
        return _URGENCY_TO_PRIORITY[classification.urgency]
    except (KeyError, TypeError) as error:
        urgency = getattr(classification.urgency, "value", classification.urgency)
        raise UnsupportedTicketUrgencyError(
            f"Unsupported ticket urgency: {urgency!r}."
        ) from error
