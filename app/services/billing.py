"""Пользователи, дневные лимиты и премиум. Все функции принимают сессию БД и,
где важно время, параметр now, чтобы их можно было тестировать."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.product import ExportLog, Payment, QueryLog, User


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def is_premium(user: User, now: datetime | None = None) -> bool:
    now = now or utcnow()
    return user.premium_until is not None and user.premium_until > now


def daily_limit(user: User, now: datetime | None = None) -> int:
    return settings.premium_daily_queries if is_premium(user, now) else settings.free_daily_queries


def make_payload(user_id: int, days: int) -> str:
    return f"premium:{user_id}:{days}"


def parse_payload(payload: str) -> tuple[int, int] | None:
    """Возвращает (user_id, days) или None, если payload не наш."""
    parts = payload.split(":")
    if len(parts) != 3 or parts[0] != "premium":
        return None
    try:
        return int(parts[1]), int(parts[2])
    except ValueError:
        return None


async def get_or_create_user(session: AsyncSession, user_id: int, username: str | None) -> User:
    stmt = insert(User).values(id=user_id, username=username)
    stmt = stmt.on_conflict_do_update(index_elements=[User.id], set_={"username": stmt.excluded.username})
    await session.execute(stmt)
    return await session.get(User, user_id, populate_existing=True)


async def set_user_domain(session: AsyncSession, user_id: int, domain: str) -> None:
    await session.execute(update(User).where(User.id == user_id).values(domain=domain))


async def queries_today(session: AsyncSession, user_id: int, now: datetime | None = None) -> int:
    now = now or utcnow()
    count = await session.scalar(
        select(func.count()).select_from(QueryLog)
        .where(QueryLog.user_id == user_id, QueryLog.created_at >= day_start(now))
    )
    return count or 0


async def record_query(session: AsyncSession, user_id: int, found: bool, at: datetime | None = None) -> None:
    extra = {"created_at": at} if at else {}
    session.add(QueryLog(user_id=user_id, found=found, **extra))


async def record_export(session: AsyncSession, user_id: int, nodes: int, edges: int) -> None:
    session.add(ExportLog(user_id=user_id, nodes=nodes, edges=edges))


async def grant_premium(
    session: AsyncSession,
    user_id: int,
    days: int,
    stars: int,
    charge_id: str,
    payload: str,
    now: datetime | None = None,
) -> datetime | None:
    """Записывает платёж и продлевает премиум. Возвращает новую дату окончания
    или None, если этот платёж уже обработан (Telegram может прислать его повторно)."""
    now = now or utcnow()
    stmt = (
        insert(Payment)
        .values(id=uuid.uuid4(), user_id=user_id, stars=stars, days=days, charge_id=charge_id, payload=payload)
        .on_conflict_do_nothing(constraint="uq_payment_charge")
        .returning(Payment.id)
    )
    if await session.scalar(stmt) is None:
        return None
    user = await session.get(User, user_id, with_for_update=True, populate_existing=True)
    base = user.premium_until if user.premium_until and user.premium_until > now else now
    user.premium_until = base + timedelta(days=days)
    return user.premium_until
