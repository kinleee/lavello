"""Attachment operations — files are stored on disk in the uploads/ directory."""
from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.db.models import Attachment

UPLOAD_DIR = Path(settings.upload_dir)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


async def save_attachment(
    session: AsyncSession,
    card_id: int,
    filename: str,
    content: bytes,
    content_type: str | None,
    uploaded_by: int,
) -> Attachment:
    ext = Path(filename).suffix
    stored_name = f"{uuid.uuid4().hex}{ext}"
    (UPLOAD_DIR / stored_name).write_bytes(content)

    att = Attachment(
        card_id=card_id,
        filename=filename,
        stored_name=stored_name,
        content_type=content_type,
        size=len(content),
        uploaded_by=uploaded_by,
    )
    session.add(att)
    await session.commit()
    await session.refresh(att)
    return att


async def list_for_card(session: AsyncSession, card_id: int) -> list[Attachment]:
    stmt = select(Attachment).where(Attachment.card_id == card_id).order_by(Attachment.uploaded_at)
    return list((await session.scalars(stmt)).all())


async def get(session: AsyncSession, attachment_id: int) -> Attachment | None:
    return await session.get(Attachment, attachment_id)


async def delete(session: AsyncSession, attachment_id: int) -> None:
    att = await session.get(Attachment, attachment_id)
    if att is None:
        return
    file_path = UPLOAD_DIR / att.stored_name
    if file_path.exists():
        file_path.unlink()
    await session.delete(att)
    await session.commit()
