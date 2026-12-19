from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class TicketIntent(str, Enum):
    GENERAL_INQUIRY = "general_inquiry"
    COMPLAINT = "complaint"
    REFUND_REQUEST = "refund_request"
    RETURN_REQUEST = "return_request"
    ORDER_STATUS = "order_status"
    TECHNICAL_SUPPORT = "technical_support"
    ACCOUNT_ISSUE = "account_issue"
    CANCELLATION_REQUEST = "cancellation_request"
    PRODUCT_INFORMATION = "product_information"
    OTHER = "other"


class TicketCategory(str, Enum):
    BILLING = "billing"
    SHIPPING = "shipping"
    PRODUCT = "product"
    TECHNICAL = "technical"
    ACCOUNT = "account"
    RETURNS = "returns"
    GENERAL = "general"


class TicketSentiment(str, Enum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    MIXED = "mixed"


class TicketUrgency(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ExtractedEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        description="The entity type, such as order_id, product, or issue."
    )
    value: str = Field(description="The value explicitly mentioned in the message.")


class ClassificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: TicketIntent = Field(
        description="The customer's primary support intent."
    )
    category: TicketCategory = Field(
        description="The broad support category most relevant to the message."
    )
    sentiment: TicketSentiment = Field(
        description="The sentiment expressed by the customer."
    )
    urgency: TicketUrgency = Field(
        description="How urgently the support team should respond."
    )
    confidence: Annotated[
        float,
        Field(
            ge=0,
            le=1,
            allow_inf_nan=False,
            description="Confidence in the classification, from 0 to 1 inclusive.",
        ),
    ]
    extracted_entities: list[ExtractedEntity] = Field(
        description=(
            "Explicitly mentioned relevant entities, such as order IDs, products, "
            "issue descriptions, or requested actions. Use an empty list when "
            "none are present; do not infer missing values."
        )
    )
    reasoning_summary: Annotated[
        str,
        Field(
            max_length=300,
            description=(
                "A brief evidence-based summary, without hidden chain-of-thought."
            ),
        ),
    ]
    suggested_action: Annotated[
        str,
        Field(
            max_length=500,
            description=(
                "A recommended next step for the support team; do not execute it."
            ),
        ),
    ]
