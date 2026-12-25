from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

from app.security import MAX_PASSWORD_BYTES
from app.state_machine import PaymentStatus

MAX_EMAIL_LENGTH = 255


def _no_nul(value: str) -> str:
    # Postgres text cannot hold NUL; reject it as a validation error instead of a 500.
    if "\x00" in value:
        raise ValueError("NUL character is not allowed")
    return value


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("Must not be blank")
    return value


def _lower_email(value: str) -> str:
    lowered = value.lower()
    # Lower case can be longer than what was typed ("İ" becomes two characters), and the
    # declared limit is checked against the typed text only.
    if len(lowered) > MAX_EMAIL_LENGTH:
        raise ValueError(f"Email is longer than {MAX_EMAIL_LENGTH} characters in lower case")
    return lowered


def _fits_bcrypt(value: str) -> str:
    if len(value.encode()) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password is longer than {MAX_PASSWORD_BYTES} bytes")
    return value


Text = Annotated[str, AfterValidator(_no_nul)]
# One account per address, whatever the case it is typed in: stored and looked up in lower case.
Email = Annotated[Text, AfterValidator(_lower_email)]


class Currency(StrEnum):
    UAH = "UAH"
    USD = "USD"
    EUR = "EUR"


# --- auth ---------------------------------------------------------------------------------


class LoginRequest(BaseModel):
    email: Email = Field(min_length=1, max_length=MAX_EMAIL_LENGTH)
    password: Text = Field(min_length=1, max_length=128)


class LoginResponse(BaseModel):
    """Merchant: access_token + token_type. Admin: mfa_required + mfa_token, then /auth/2fa."""

    access_token: str | None = None
    token_type: str | None = None
    mfa_required: bool | None = None
    mfa_token: str | None = None


class TwoFactorRequest(BaseModel):
    mfa_token: Text = Field(min_length=1, max_length=2048)
    code: Text = Field(min_length=1, max_length=16)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


# --- merchants ----------------------------------------------------------------------------


class MerchantCreate(BaseModel):
    name: Annotated[Text, AfterValidator(_not_blank)] = Field(min_length=1, max_length=100)
    email: Email = Field(min_length=3, max_length=MAX_EMAIL_LENGTH, pattern=r"^[^@\s]+@[^@\s]+$")
    password: Annotated[Text, AfterValidator(_fits_bcrypt)] = Field(min_length=8, max_length=72)


class MerchantOut(BaseModel):
    id: UUID
    name: str
    email: str
    created_at: datetime


# --- payments -----------------------------------------------------------------------------

MAX_AMOUNT = 100_000_000  # 1,000,000.00; keeps sums far inside the integer column


class PaymentCreate(BaseModel):
    amount: int = Field(
        strict=True, gt=0, le=MAX_AMOUNT, description="Minor units, e.g. 1050 = 10.50"
    )
    currency: Currency
    description: Text = Field(default="", max_length=255)
    card_token: Annotated[Text, AfterValidator(_not_blank)] = Field(min_length=1, max_length=64)


class PaymentOut(BaseModel):
    id: UUID
    merchant_id: UUID
    amount: int
    currency: Currency
    description: str
    card_token: str
    status: PaymentStatus
    failure_reason: str | None = None
    refunded_amount: int
    created_at: datetime
    updated_at: datetime


class PaymentList(BaseModel):
    items: list[PaymentOut]
    total: int
    limit: int
    offset: int


class RefundCreate(BaseModel):
    amount: int = Field(strict=True, gt=0, le=MAX_AMOUNT, description="Minor units")


class RefundOut(BaseModel):
    id: UUID
    payment_id: UUID
    amount: int
    payment_status: PaymentStatus
    refunded_amount: int
    created_at: datetime
