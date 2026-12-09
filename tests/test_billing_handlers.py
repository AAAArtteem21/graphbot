from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.bot import billing_handlers
from app.core.config import settings


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class FakeSession:
    def __init__(self, payment):
        self.payment = payment

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    def begin(self):
        return FakeTransaction()

    async def scalar(self, statement):
        return self.payment


def make_message(text: str, user_id: int, payment=None):
    session = FakeSession(payment)
    bot = SimpleNamespace(refund_star_payment=AsyncMock())
    message = SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(id=user_id),
        bot=bot,
        answer=AsyncMock(),
    )
    return message, session


@pytest.mark.asyncio
async def test_refund_rejects_non_admin_without_calling_telegram(monkeypatch):
    monkeypatch.setattr(settings, "admin_user_ids", "123")
    payment = SimpleNamespace(user_id=456, charge_id="charge-1", stars=100, refunded_at=None)
    message, session = make_message("/refund charge-1", 999, payment)
    monkeypatch.setattr(billing_handlers, "SessionLocal", lambda: session)

    await billing_handlers.on_admin_refund(message)

    message.answer.assert_awaited_once_with("Команда доступна только администраторам.")
    message.bot.refund_star_payment.assert_not_awaited()


@pytest.mark.asyncio
async def test_admin_refund_marks_payment_after_telegram_succeeds(monkeypatch):
    monkeypatch.setattr(settings, "admin_user_ids", "123, 789")
    payment = SimpleNamespace(user_id=456, charge_id="charge-1", stars=100, refunded_at=None)
    message, session = make_message("/refund charge-1", 789, payment)
    monkeypatch.setattr(billing_handlers, "SessionLocal", lambda: session)

    await billing_handlers.on_admin_refund(message)

    message.bot.refund_star_payment.assert_awaited_once_with(
        user_id=456,
        telegram_payment_charge_id="charge-1",
    )
    assert payment.refunded_at is not None
    assert payment.refunded_at.tzinfo == UTC
    message.answer.assert_awaited_once_with(
        "Возврат 100 ⭐ пользователю <code>456</code> выполнен."
    )


@pytest.mark.asyncio
async def test_admin_refund_does_not_refund_already_refunded_payment(monkeypatch):
    monkeypatch.setattr(settings, "admin_user_ids", "123")
    refunded_at = datetime(2026, 12, 1, tzinfo=UTC)
    payment = SimpleNamespace(user_id=456, charge_id="charge-1", stars=100, refunded_at=refunded_at)
    message, session = make_message("/refund charge-1", 123, payment)
    monkeypatch.setattr(billing_handlers, "SessionLocal", lambda: session)

    await billing_handlers.on_admin_refund(message)

    message.bot.refund_star_payment.assert_not_awaited()
    assert payment.refunded_at == refunded_at
    message.answer.assert_awaited_once_with("Этот платёж уже возвращён.")


@pytest.mark.asyncio
async def test_failed_telegram_refund_does_not_mark_payment_refunded(monkeypatch):
    monkeypatch.setattr(settings, "admin_user_ids", "123")
    payment = SimpleNamespace(user_id=456, charge_id="charge-1", stars=100, refunded_at=None)
    message, session = make_message("/refund charge-1", 123, payment)
    message.bot.refund_star_payment.side_effect = RuntimeError("Telegram API failure")
    monkeypatch.setattr(billing_handlers, "SessionLocal", lambda: session)

    await billing_handlers.on_admin_refund(message)

    message.bot.refund_star_payment.assert_awaited_once()
    assert payment.refunded_at is None
    message.answer.assert_awaited_once_with(
        "Не удалось выполнить возврат. Проверьте платежи и попробуйте позже."
    )
