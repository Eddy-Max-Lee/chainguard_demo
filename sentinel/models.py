from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Withdrawal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Decimal = Field(gt=0, le=100000000, max_digits=18, decimal_places=6)
    address: str = Field(pattern=r"^0x[a-fA-F0-9]{40}$")
    chain_id: Literal[56] = 56
    account_age_days: int = Field(default=365, ge=0, le=36500)
    first_withdrawal: bool = False
    new_address: bool = False
    recent_deposit: bool = False
    historical_average: Decimal = Field(default=Decimal("5000"), gt=0, le=100000000)


class DemoRequest(BaseModel):
    scenario: Literal["normal", "suspicious"]


class CareMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class ReviewRequest(BaseModel):
    action: Literal["approve", "hold", "escalate"]
    reviewer: str = Field(min_length=2, max_length=80, pattern=r"\S")
    reason: str = Field(min_length=4, max_length=1000, pattern=r"\S")
