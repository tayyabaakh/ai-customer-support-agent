from enum import Enum


class UserRole(str, Enum):
    ADMIN = "admin"
    SUPPORT_AGENT = "support_agent"


class TicketStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    WAITING = "waiting"
    RESOLVED = "resolved"
    CLOSED = "closed"


class TicketPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TicketSource(str, Enum):
    WEBSITE = "website"
    EMAIL = "email"
    TELEGRAM = "telegram"
    MANUAL = "manual"


class SenderType(str, Enum):
    CUSTOMER = "customer"
    AGENT = "agent"
    AI = "AI"


class TicketResponseDraftStatus(str, Enum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
