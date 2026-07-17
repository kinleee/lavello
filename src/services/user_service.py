"""User helpers."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import User


async def get_or_create_system_user(session: AsyncSession) -> User:
    """Default system user used on the web when 'who did it' is unknown."""
    user = await session.scalar(select(User).where(User.is_system.is_(True)))
    if user is None:
        user = User(telegram_id=None, username="system", full_name="System (Web)", is_system=True)
        session.add(user)
        await session.commit()
        await session.refresh(user)
    return user


async def create_user(
    session: AsyncSession,
    full_name: str,
    username: str | None = None,
    telegram_id: int | None = None,
) -> User:
    """Adds a new user from the web. If telegram_id (chat_id) is provided, notifications can be sent to them."""
    user = User(full_name=full_name, username=username or None, telegram_id=telegram_id)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def list_users(session: AsyncSession, include_inactive: bool = False) -> list[User]:
    stmt = select(User).where(User.is_system.is_(False))
    if not include_inactive:
        stmt = stmt.where(User.is_active.is_(True))
    return list((await session.scalars(stmt.order_by(User.full_name))).all())


async def update_user(
    session: AsyncSession,
    user_id: int,
    *,
    full_name: str | None = None,
    username: str | None = None,
    telegram_id: int | None = None,
    clear_telegram: bool = False,
    is_admin: bool | None = None,
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise ValueError("User not found")
    if full_name is not None:
        user.full_name = full_name
    if username is not None:
        user.username = username or None
    if clear_telegram:
        user.telegram_id = None
    elif telegram_id is not None:
        user.telegram_id = telegram_id
    if is_admin is not None:
        user.is_admin = is_admin
    await session.commit()
    await session.refresh(user)
    return user


async def set_active(session: AsyncSession, user_id: int, active: bool) -> None:
    user = await session.get(User, user_id)
    if user is None or user.is_system:
        return
    user.is_active = active
    await session.commit()


async def resolve_actor(session: AsyncSession, actor_id: int | None) -> int:
    if actor_id:
        return actor_id
    return (await get_or_create_system_user(session)).id
