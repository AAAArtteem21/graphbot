from datetime import datetime, timedelta, timezone

import pytest_asyncio
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.models.product import ExportLog, Payment, QueryLog, User
from app.services import billing

TEST_USER = 9_000_000_000_001
NOW = datetime(2026, 12, 4, 15, 30, tzinfo=timezone.utc)


def test_payload_roundtrip():
    assert billing.parse_payload(billing.make_payload(123, 30)) == (123, 30)


def test_parse_payload_rejects_garbage():
    for bad in ["", "premium", "premium:1", "premium:x:30", "buy:1:30", "premium:1:30:9"]:
        assert billing.parse_payload(bad) is None


@pytest_asyncio.fixture
async def user(session):
    async def cleanup():
        await session.rollback()
        for model in (Payment, QueryLog, ExportLog):
            await session.execute(delete(model).where(model.user_id == TEST_USER))
        await session.execute(delete(User).where(User.id == TEST_USER))
        await session.commit()

    await cleanup()
    u = await billing.get_or_create_user(session, TEST_USER, "tester")
    await session.commit()
    yield u
    await cleanup()


async def test_get_or_create_updates_username_without_duplicates(session, user):
    again = await billing.get_or_create_user(session, TEST_USER, "renamed")
    await session.commit()
    assert again.username == "renamed"
    count = await session.scalar(select(func.count()).select_from(User).where(User.id == TEST_USER))
    assert count == 1


async def test_limits_free_vs_premium(session, user):
    assert not billing.is_premium(user, NOW)
    assert billing.daily_limit(user, NOW) == settings.free_daily_queries

    user.premium_until = NOW + timedelta(days=1)
    assert billing.is_premium(user, NOW)
    assert billing.daily_limit(user, NOW) == settings.premium_daily_queries
    assert not billing.is_premium(user, NOW + timedelta(days=2))


async def test_queries_today_counts_only_current_utc_day(session, user):
    await billing.record_query(session, TEST_USER, True, at=NOW - timedelta(days=1))
    await billing.record_query(session, TEST_USER, True, at=NOW.replace(hour=0, minute=1))
    await billing.record_query(session, TEST_USER, False, at=NOW)
    await session.commit()
    assert await billing.queries_today(session, TEST_USER, now=NOW) == 2


async def test_grant_premium_is_idempotent_and_stacks(session, user):
    first = await billing.grant_premium(session, TEST_USER, 30, 100, "charge-A", "p", now=NOW)
    await session.commit()
    assert first == NOW + timedelta(days=30)

    duplicate = await billing.grant_premium(session, TEST_USER, 30, 100, "charge-A", "p", now=NOW)
    await session.commit()
    assert duplicate is None
    assert (await session.get(User, TEST_USER, populate_existing=True)).premium_until == first

    second = await billing.grant_premium(session, TEST_USER, 30, 100, "charge-B", "p", now=NOW + timedelta(days=10))
    await session.commit()
    assert second == first + timedelta(days=30)

    late = second + timedelta(days=5)
    third = await billing.grant_premium(session, TEST_USER, 30, 100, "charge-C", "p", now=late)
    await session.commit()
    assert third == late + timedelta(days=30)

async def test_set_user_domain_persists_and_survives_username_updates(session, user):
    await billing.set_user_domain(session, TEST_USER, "history")
    await session.commit()
    again = await billing.get_or_create_user(session, TEST_USER, "renamed")
    assert again.domain == "history"
