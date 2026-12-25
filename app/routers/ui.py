"""Minimal server-rendered UI (object under test for the Playwright suite; deliberately plain).

Session = the same JWT the API uses, kept in an HttpOnly, SameSite=Lax cookie. The handlers
reuse the API route functions, so the UI can never disagree with the API about the rules.
Flash messages travel in a one-shot cookie across the post/redirect/get round trip.
"""

import uuid
from datetime import UTC, date, datetime, time
from typing import Annotated
from urllib.parse import quote, unquote
from uuid import UUID

import pyotp
from fastapi import APIRouter, Cookie, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import request_log
from app.config import get_settings
from app.db import Merchant, User, get_session
from app.errors import ApiError
from app.routers import auth, payments
from app.schemas import MAX_AMOUNT, Currency, PaymentCreate, RefundCreate
from app.security import (
    Principal,
    create_access_token,
    create_mfa_token,
    decode_token,
    principal_from_token,
    verify_password,
)
from app.state_machine import PaymentStatus
from app.templating import keep_out_of_cache, templates

router = APIRouter(prefix="/ui", include_in_schema=False)
SESSION_COOKIE = "session"
MFA_COOKIE = "mfa"
FLASH_COOKIE = "flash"
REFUNDABLE = {PaymentStatus.CAPTURED.value, PaymentStatus.PARTIALLY_REFUNDED.value}
ADMIN_LIST_LIMIT = 50
NEW_PAYMENT_DEFAULTS = {
    "amount": "",
    "currency": Currency.UAH.value,
    "description": "",
    "card_token": "tok_success",
}
# One message per field, so a refused form says what to correct.
FIELD_ERRORS = {
    "amount": (
        f"Amount must be a whole number of minor units from 1 to {MAX_AMOUNT}, "
        "such as 1050 for 10.50"
    ),
    "currency": "Currency must be one of " + ", ".join(c.value for c in Currency),
    "description": "Description must be at most 255 characters",
    "card_token": "Card token must be 1 to 64 characters",
}


def _redirect(url: str, flash: tuple[str, str] | None = None) -> RedirectResponse:
    response = RedirectResponse(url, status_code=303)
    if flash:
        response.set_cookie(
            FLASH_COOKIE, quote(f"{flash[0]}|{flash[1]}"), path="/ui", httponly=True
        )
    return response


def _render(
    request: Request,
    name: str,
    principal: Principal | None = None,
    error: str | None = None,
    **context: object,
) -> HTMLResponse:
    """`error` is a message about this very request; otherwise the flash cookie is shown."""
    flash = None
    if raw := request.cookies.get(FLASH_COOKIE):
        level, _, text = unquote(raw).partition("|")
        flash = {"level": level, "text": text}
    shown = {"level": "error", "text": error} if error else flash
    page = templates.TemplateResponse(
        request, name, {"principal": principal, "flash": shown, **context}
    )
    if flash:
        page.delete_cookie(FLASH_COOKIE, path="/ui")
    return keep_out_of_cache(page)


def _deny(principal: Principal | None) -> RedirectResponse:
    """Pages below are for merchants: anonymous visitors log in, admins go to their landing page."""
    return _redirect("/ui/login" if principal is None else "/ui/payments")


def _start_session(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=get_settings().access_token_ttl_s,
        path="/ui",
        httponly=True,
        samesite="lax",
        # `secure` stays off: the lab runs over plain http on localhost and in CI.
    )


def current_principal(
    session_cookie: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
    db: Session = Depends(get_session),
) -> Principal | None:
    """None when there is no valid session; handlers then redirect to the login page."""
    if not session_cookie:
        return None
    try:
        principal = principal_from_token(session_cookie)
    except ApiError:
        return None
    if principal.role == "merchant":
        # Same rule as the API's require_merchant: a session can outlive its merchant.
        if db.scalar(select(Merchant.id).where(Merchant.id == principal.merchant_id)) is None:
            return None
        request_log.bind(merchant_id=principal.merchant_id)
    return principal


def _uuid_or_none(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


def _minor_units(text: str) -> int:
    """ASCII digits only: int() alone also takes "1_000", "+5" and other scripts' digits."""
    digits = text.strip()
    if not (digits.isascii() and digits.isdigit()):
        raise ValueError("not a whole number of minor units")
    return int(digits)


def _user_by_email(db: Session, email: str) -> User | None:
    if "\x00" in email:  # Postgres text cannot hold NUL, so nobody has such an email
        return None

    def find(address: str) -> User | None:
        return db.scalar(select(User).where(User.email == address))

    # Stored emails are lower case; the exact match first keeps any other stored spelling usable.
    return find(email) or find(email.lower())


# --- login / 2fa -----------------------------------------------------------------------------


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    return _render(request, "login.html")


@router.post("/login")
def login(
    email: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    db: Session = Depends(get_session),
) -> RedirectResponse:
    user = _user_by_email(db, email)
    if user is None:
        verify_password(password, auth.dummy_hash())  # same timing as a wrong password
        return _redirect("/ui/login", ("error", "Invalid email or password"))
    if not verify_password(password, user.password_hash):
        return _redirect("/ui/login", ("error", "Invalid email or password"))
    if user.role == "admin":
        response = _redirect("/ui/2fa")
        response.set_cookie(
            MFA_COOKIE,
            create_mfa_token(user.id),
            max_age=get_settings().mfa_token_ttl_s,
            path="/ui",
            httponly=True,
            samesite="lax",
        )
        return response
    response = _redirect("/ui/payments")
    _start_session(response, create_access_token(user.id, "merchant", user.merchant_id))
    return response


@router.get("/2fa", response_class=HTMLResponse)
def two_factor_page(request: Request) -> Response:
    if MFA_COOKIE not in request.cookies:
        return _redirect("/ui/login")
    return _render(request, "two_factor.html")


@router.post("/2fa")
def two_factor(
    code: Annotated[str, Form()] = "",
    mfa_cookie: Annotated[str | None, Cookie(alias=MFA_COOKIE)] = None,
    db: Session = Depends(get_session),
) -> RedirectResponse:
    if not mfa_cookie:
        return _redirect("/ui/login")
    try:
        claims = decode_token(mfa_cookie, "mfa")
    except ApiError:
        return _redirect("/ui/login", ("error", "Verification expired, log in again"))
    user = db.get(User, UUID(claims["sub"]))
    if user is None or user.totp_secret is None:
        return _redirect("/ui/login")
    if not pyotp.TOTP(user.totp_secret).verify(code, valid_window=1):
        return _redirect("/ui/2fa", ("error", "Wrong verification code"))
    response = _redirect("/ui/payments")
    _start_session(response, create_access_token(user.id, "admin", None))
    response.delete_cookie(MFA_COOKIE, path="/ui")
    return response


@router.post("/logout")
def logout() -> RedirectResponse:
    response = _redirect("/ui/login")
    response.delete_cookie(SESSION_COOKIE, path="/ui")
    return response


# --- payments --------------------------------------------------------------------------------


def _day_bound(value: str, *, end: bool) -> datetime | None:
    """`YYYY-MM-DD` from a date input -> first/last instant of that day in UTC."""
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    if end:
        return datetime.combine(day, time.max, tzinfo=UTC)
    return datetime.combine(day, time.min, tzinfo=UTC)


def _status_or_none(value: str) -> PaymentStatus | None:
    try:
        return PaymentStatus(value)
    except ValueError:
        return None


@router.get("")
def root() -> RedirectResponse:
    return _redirect("/ui/payments")


@router.get("/payments", response_class=HTMLResponse)
def payments_page(
    request: Request,
    status: str = "",
    created_from: str = "",
    created_to: str = "",
    principal: Principal | None = Depends(current_principal),
    db: Session = Depends(get_session),
) -> Response:
    if principal is None:
        return _redirect("/ui/login")
    if principal.role == "admin":
        newest = select(Merchant).order_by(Merchant.created_at.desc()).limit(ADMIN_LIST_LIMIT)
        merchants = list(db.scalars(newest))
        total = db.scalar(select(func.count()).select_from(Merchant)) or 0
        return _render(
            request,
            "admin.html",
            principal,
            merchants=merchants,
            truncated=total > len(merchants),
        )
    page = payments.list_payments(
        status=_status_or_none(status),
        created_from=_day_bound(created_from, end=False),
        created_to=_day_bound(created_to, end=True),
        limit=100,
        offset=0,
        principal=principal,
        session=db,
    )
    return _render(
        request,
        "payments.html",
        principal,
        page=page,
        statuses=[s.value for s in PaymentStatus],
        filters={"status": status, "created_from": created_from, "created_to": created_to},
    )


def _new_payment_form(
    request: Request,
    principal: Principal,
    values: dict[str, str],
    idempotency_key: str,
    error: str | None = None,
) -> HTMLResponse:
    return _render(
        request,
        "payment_new.html",
        principal,
        error=error,
        currencies=[c.value for c in Currency],
        values=values,
        idempotency_key=idempotency_key,
    )


@router.get("/payments/new", response_class=HTMLResponse)
def new_payment_page(
    request: Request, principal: Principal | None = Depends(current_principal)
) -> Response:
    if principal is None or principal.role == "admin":
        return _deny(principal)
    # One key per rendered form: a double click or a resubmit replays instead of paying twice.
    return _new_payment_form(request, principal, NEW_PAYMENT_DEFAULTS, str(uuid.uuid4()))


@router.post("/payments/new")
def create_payment(
    request: Request,
    amount: Annotated[str, Form()] = "",
    currency: Annotated[str, Form()] = "",
    card_token: Annotated[str, Form()] = "",
    idempotency_key: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    principal: Principal | None = Depends(current_principal),
    db: Session = Depends(get_session),
) -> Response:
    if principal is None or principal.role == "admin":
        return _deny(principal)
    values = {
        "amount": amount,
        "currency": currency,
        "description": description,
        "card_token": card_token,
    }

    def refused(error: str, key: str) -> HTMLResponse:
        """The form again, with what was typed. The key stays while nothing is stored under it."""
        return _new_payment_form(request, principal, values, key, error)

    # The API's limits for its Idempotency-Key header, plus the NUL that Postgres cannot store.
    if not 1 <= len(idempotency_key) <= 255 or "\x00" in idempotency_key:
        return refused("Check the amount, currency and card token", str(uuid.uuid4()))
    try:
        body = PaymentCreate.model_validate({**values, "amount": _minor_units(amount)})
    except ValidationError as exc:
        return refused(FIELD_ERRORS[str(exc.errors()[0]["loc"][0])], idempotency_key)
    except ValueError:
        return refused(FIELD_ERRORS["amount"], idempotency_key)
    try:
        payment = payments.create_payment(
            body, Response(), idempotency_key, principal=principal, session=db
        )
    except ApiError:  # the key already made a payment with other values
        return refused(
            "This form was already used for a payment. Check the list, then submit again "
            "to create another one.",
            str(uuid.uuid4()),
        )
    return _redirect(f"/ui/payments/{payment.id}", ("success", "Payment created"))


@router.get("/payments/{payment_id}", response_class=HTMLResponse)
def payment_page(
    request: Request,
    payment_id: str,
    principal: Principal | None = Depends(current_principal),
    db: Session = Depends(get_session),
) -> Response:
    if principal is None or principal.role == "admin":
        return _deny(principal)
    not_found = _redirect("/ui/payments", ("error", "Payment not found"))
    if (parsed := _uuid_or_none(payment_id)) is None:
        return not_found
    try:
        payment = payments.get_payment(parsed, principal=principal, session=db)
    except ApiError:
        return not_found
    return _render(
        request,
        "payment_detail.html",
        principal,
        payment=payment,
        refundable=payment.status in REFUNDABLE,
        remaining=payment.amount - payment.refunded_amount,
    )


@router.get("/payments/{payment_id}/status")
def payment_status(
    payment_id: str,
    principal: Principal | None = Depends(current_principal),
    db: Session = Depends(get_session),
) -> JSONResponse:
    """The one JSON endpoint of the UI: the page's "Refresh status" button fetches it."""
    if principal is None or principal.role == "admin":
        return JSONResponse({"code": "unauthorized"}, status_code=401)
    if (parsed := _uuid_or_none(payment_id)) is None:
        return JSONResponse(
            {"code": "payment_not_found", "message": "Payment not found"}, status_code=404
        )
    try:
        payment = payments.get_payment(parsed, principal=principal, session=db)
    except ApiError as exc:
        return JSONResponse(exc.body, status_code=exc.status_code)
    return JSONResponse({"status": payment.status})


@router.post("/payments/{payment_id}/refund")
def refund(
    payment_id: str,
    amount: Annotated[str, Form()] = "",
    refunded_amount: Annotated[str, Form()] = "",
    principal: Principal | None = Depends(current_principal),
    db: Session = Depends(get_session),
) -> RedirectResponse:
    if principal is None or principal.role == "admin":
        return _deny(principal)
    if (parsed := _uuid_or_none(payment_id)) is None:
        return _redirect("/ui/payments", ("error", "Payment not found"))
    target = f"/ui/payments/{parsed}"
    assert principal.merchant_id is not None  # a merchant always has one
    try:
        body = RefundCreate.model_validate({"amount": _minor_units(amount)})
        # The row stays locked until the refund commits, so of two posts of one rendered form
        # the second reads the new refunded amount and is turned away.
        payment = payments._get_for_update(db, parsed, principal.merchant_id)
        if refunded_amount != str(payment.refunded_amount):
            db.rollback()  # nothing to write: let the next request have the row
            reason = (
                "The payment has changed since this page was opened."
                if refunded_amount
                else "The refund form was incomplete."
            )
            return _redirect(target, ("error", f"{reason} Check the amount and try again."))
        payments.refund_payment(parsed, body, principal=principal, session=db)
    except ValueError:
        return _redirect(target, ("error", "Enter the refund amount in minor units"))
    except ApiError as exc:
        db.rollback()  # a refused refund still holds the row lock
        return _redirect(target, ("error", exc.body["message"] or exc.body["code"]))
    return _redirect(target, ("success", "Refund created"))
