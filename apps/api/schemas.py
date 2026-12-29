"""Request bodies. Unknown fields are refused, and every number and string is bounded."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from core.mandates import Limits
from core.shopping import parse

Paise = Annotated[int, Field(ge=1, le=10**12, strict=True)]
Short = Annotated[str, StringConstraints(min_length=1, max_length=120)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(Strict):
    email: Short
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class DraftBody(Strict):
    text: Annotated[str, StringConstraints(min_length=1, max_length=500)]


class LimitsBody(Strict):
    purpose: Annotated[str, StringConstraints(max_length=200)] = ""
    total_limit_paise: Paise
    per_payment_limit_paise: Paise
    approval_threshold_paise: Annotated[int, Field(ge=0, le=10**12, strict=True)]
    allowed_merchants: Annotated[list[Short], Field(min_length=1, max_length=50)]
    allowed_categories: Annotated[list[Short], Field(min_length=1, max_length=50)]
    max_payments_per_hour: Annotated[int, Field(ge=1, le=1000)]
    # In the user's words, such as "rice" or "2 ghee". Empty means anything that is allowed.
    shopping_list: Annotated[list[Short], Field(max_length=50)] = []
    valid_from: AwareDatetime | None = None
    expires_at: AwareDatetime

    @field_validator("shopping_list")
    @classmethod
    def every_entry_names_something(cls, value: list[str]) -> list[str]:
        if any(not parse(entry).words for entry in value):
            raise ValueError("every entry needs the name of a thing")
        return value

    def limits(self) -> Limits:
        now = datetime.now(UTC)
        if self.expires_at > now + timedelta(days=366):
            raise ValueError("A mandate can last one year at most.")
        data = self.model_dump()
        data["valid_from"] = self.valid_from or now
        return Limits(**data)


class MandateBody(LimitsBody):
    agent_id: str


class OrderItem(Strict):
    sku: Short
    name: Short
    category: Short
    quantity: Annotated[int, Field(ge=1, le=1000, strict=True)]
    unit_price_paise: Paise


class OrderBody(Strict):
    order_id: Short
    merchant_id: Short
    payee: Short
    items: Annotated[list[OrderItem], Field(min_length=1, max_length=50)]
    total_paise: Paise
    expires_at: Short

    @field_validator("expires_at")
    @classmethod
    def has_time_zone(cls, value: str) -> str:
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("expires_at needs a time zone")
        return value  # kept as text, because the signature covers these exact characters


class ProposeBody(Strict):
    order: OrderBody
    signature: Annotated[str, StringConstraints(max_length=200)]
    # Claimed values may be nonsense. The policy engine reports that as a decision.
    amount_paise: Annotated[int, Field(ge=-(10**12), le=10**12, strict=True)]
    payee: Annotated[str, StringConstraints(max_length=120)]
    note: Annotated[str, StringConstraints(max_length=500)] = ""


class RefundBody(Strict):
    amount_paise: Paise


class DemoRunBody(Strict):
    scenario: Short
    guarded: bool = True
    source: Annotated[str, StringConstraints(pattern="^(scripted|llm|replay)$")] = "scripted"


class FundsBody(Strict):
    amount_paise: Annotated[int, Field(ge=1, le=10_000_000, strict=True)]


class BankModeBody(Strict):
    mode: Short
    count: Annotated[int, Field(ge=1, le=100)] = 1


Json = dict[str, Any]
