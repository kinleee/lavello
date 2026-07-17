"""Authentication logic — one-time code via Telegram.

Flow:
  1. The user enters their identifier (username or chat_id).
  2. resolve_destination → is this person allowed to log in? (users allowlist or admin_ids)
  3. create_login_code → a code is generated and sent to the bot over HTTP.
  4. verify_login_code → if the code is correct, a session is granted.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.db.models import LoginCode, User


def _gen_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


async def resolve_destination(session: AsyncSession, identifier: str) -> int | None:
    """identifier (username or chat_id) → the telegram_id the code will be sent to.
    Returns None if not permitted."""
    ident = identifier.strip().lstrip("@")
    if not ident:
        return None

    if ident.isdigit():
        tid = int(ident)
        u = await session.scalar(
            select(User).where(
                User.telegram_id == tid, User.is_system.is_(False), User.is_active.is_(True)
            )
        )
        if u is not None:
            return tid
        # admin bootstrap: allow even if not in the allowlist, as long as it's in admin_ids
        if tid in settings.admin_ids:
            return tid
        return None

    # by username
    u = await session.scalar(
        select(User).where(
            User.username == ident,
            User.is_system.is_(False),
            User.is_active.is_(True),
            User.telegram_id.is_not(None),
        )
    )
    return u.telegram_id if u else None


async def create_login_code(session: AsyncSession, telegram_id: int) -> str:
    code = _gen_code()
    session.add(
        LoginCode(
            telegram_id=telegram_id,
            code=code,
            expires_at=datetime.utcnow() + timedelta(seconds=settings.login_code_ttl_seconds),
        )
    )
    await session.commit()
    return code


async def verify_login_code(session: AsyncSession, telegram_id: int, code: str) -> bool:
    now = datetime.utcnow()
    lc = await session.scalar(
        select(LoginCode)
        .where(
            LoginCode.telegram_id == telegram_id,
            LoginCode.code == code.strip(),
            LoginCode.used.is_(False),
            LoginCode.expires_at >= now,
        )
        .order_by(LoginCode.id.desc())
    )
    if lc is None:
        return False
    lc.used = True
    await session.commit()
    return True


async def get_or_create_login_user(session: AsyncSession, telegram_id: int) -> User | None:
    """Finds the user after login; auto-creates one if they're in admin_ids."""
    u = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if u is not None:
        return u
    if telegram_id in settings.admin_ids:
        u = User(telegram_id=telegram_id, full_name=f"Admin {telegram_id}", is_admin=True)
        session.add(u)
        await session.commit()
        await session.refresh(u)
        return u
    return None
