"""Card operations — on every change, history (CardMovement / ActivityLog) is recorded."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import ActivityLog, BoardList, Card, CardAssignee, CardMovement, Priority


async def create_card(
    session: AsyncSession,
    board_id: int,
    list_id: int,
    title: str,
    created_by: int,
    description: str | None = None,
    priority: Priority = Priority.medium,
    due_date: datetime | None = None,
) -> Card:
    card = Card(
        board_id=board_id,
        list_id=list_id,
        title=title,
        description=description,
        priority=priority,
        due_date=due_date,
        created_by=created_by,
    )
    session.add(card)
    await session.flush()

    # History: the card was created in this column for the first time (from_list_id = None)
    session.add(CardMovement(card_id=card.id, from_list_id=None, to_list_id=list_id, moved_by=created_by))
    session.add(ActivityLog(board_id=board_id, card_id=card.id, user_id=created_by, action="card_created"))

    await session.commit()
    await session.refresh(card)
    return card


async def move_card(session: AsyncSession, card_id: int, to_list_id: int, moved_by: int) -> Card:
    card = await session.get(Card, card_id)
    if card is None:
        raise ValueError("Card not found")

    from_list_id = card.list_id
    if from_list_id == to_list_id:
        return card  # no change

    target_list = await session.get(BoardList, to_list_id)
    card.list_id = to_list_id

    # If moved to a completion column, set completed_at; otherwise reset it (moved back)
    if target_list is not None and target_list.is_done_column:
        card.completed_at = card.completed_at or datetime.utcnow()
    elif target_list is not None and not target_list.is_done_column:
        card.completed_at = None

    session.add(
        CardMovement(card_id=card_id, from_list_id=from_list_id, to_list_id=to_list_id, moved_by=moved_by)
    )
    session.add(
        ActivityLog(board_id=card.board_id, card_id=card_id, user_id=moved_by, action="card_moved")
    )

    await session.commit()
    await session.refresh(card)
    return card


async def assign_user(session: AsyncSession, card_id: int, user_id: int, by_user: int) -> None:
    exists = await session.scalar(
        select(CardAssignee).where(CardAssignee.card_id == card_id, CardAssignee.user_id == user_id)
    )
    if exists:
        return
    session.add(CardAssignee(card_id=card_id, user_id=user_id))
    card = await session.get(Card, card_id)
    session.add(
        ActivityLog(
            board_id=card.board_id if card else None,
            card_id=card_id,
            user_id=by_user,
            action="assignee_added",
        )
    )
    await session.commit()


async def update_card(
    session: AsyncSession,
    card_id: int,
    *,
    title: str | None = None,
    description: str | None = None,
    priority: Priority | None = None,
    due_date: datetime | None = None,
    clear_due: bool = False,
) -> Card:
    card = await session.get(Card, card_id)
    if card is None:
        raise ValueError("Card not found")
    if title is not None:
        card.title = title
    if description is not None:
        card.description = description
    if priority is not None:
        card.priority = priority
    if clear_due:
        card.due_date = None
    elif due_date is not None:
        card.due_date = due_date
    await session.commit()
    await session.refresh(card)
    return card


async def delete_card(session: AsyncSession, card_id: int) -> None:
    card = await session.get(Card, card_id)
    if card is None:
        return
    await session.delete(card)  # assignees/movements/attachments are deleted via cascade
    await session.commit()


async def unassign_user(session: AsyncSession, card_id: int, user_id: int, by_user: int) -> None:
    row = await session.scalar(
        select(CardAssignee).where(CardAssignee.card_id == card_id, CardAssignee.user_id == user_id)
    )
    if row is None:
        return
    await session.delete(row)
    card = await session.get(Card, card_id)
    session.add(
        ActivityLog(
            board_id=card.board_id if card else None,
            card_id=card_id,
            user_id=by_user,
            action="assignee_removed",
        )
    )
    await session.commit()


async def get_cards_in_list(session: AsyncSession, list_id: int) -> list[Card]:
    stmt = (
        select(Card)
        .where(Card.list_id == list_id, Card.is_archived.is_(False))
        .order_by(Card.position, Card.created_at)
    )
    return list((await session.scalars(stmt)).all())
