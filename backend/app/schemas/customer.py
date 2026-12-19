from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints


class CustomerResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
    ]
    email: EmailStr
    phone: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
    ] | None = None

    def normalized_email(self) -> str:
        return str(self.email).strip().lower()


class CustomerResolveResponse(BaseModel):
    customer_id: int
