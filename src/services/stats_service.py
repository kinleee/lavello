"""Analytics — derives statistics from the collected data.

All metrics are based on the CardMovement + Card tables. Results are returned
as simple dicts/lists for both the bot (text) and the web panel (charts).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import BoardList, Card, CardMovement


async def full_stats(session: AsyncSession, board_id: int) -> dict:
    """Collects all metrics into a single dict — for both the web API and the dashboard image."""
    return {
        "summary": await board_summary(session, board_id),
        "cycle_time_hours": await avg_cycle_time_hours(session, board_id),
        "throughput": await throughput_by_day(session, board_id),
        "bottleneck": await bottleneck_by_list(session, board_id),
        "workload": await workload_by_user(session, board_id),
    }


async def board_summary(session: AsyncSession, board_id: int) -> dict:
    """Overall picture: how many cards in each column, and total/completed/overdue counts."""
    lists = list(
        (await session.scalars(select(BoardList).where(BoardList.board_id == board_id).order_by(BoardList.position))).all()
    )

    per_list = []
    for lst in lists:
        count = await session.scalar(
            select(func.count(Card.id)).where(Card.list_id == lst.id, Card.is_archived.is_(False))
        )
        per_list.append({"list": lst.name, "count": count or 0, "is_done": lst.is_done_column})

    total = await session.scalar(
        select(func.count(Card.id)).where(Card.board_id == board_id, Card.is_archived.is_(False))
    )
    completed = await session.scalar(
        select(func.count(Card.id)).where(
            Card.board_id == board_id, Card.completed_at.is_not(None), Card.is_archived.is_(False)
        )
    )
    now = datetime.utcnow()
    overdue = await session.scalar(
        select(func.count(Card.id)).where(
            Card.board_id == board_id,
            Card.is_archived.is_(False),
            Card.completed_at.is_(None),
            Card.due_date.is_not(None),
            Card.due_date < now,
        )
    )

    return {
        "per_list": per_list,
        "total": total or 0,
        "completed": completed or 0,
        "overdue": overdue or 0,
    }


async def avg_cycle_time_hours(session: AsyncSession, board_id: int, days: int = 30) -> float | None:
    """Average creation → completion time (hours) for cards completed in the last `days` days."""
    since = datetime.utcnow() - timedelta(days=days)
    stmt = select(Card.created_at, Card.completed_at).where(
        Card.board_id == board_id,
        Card.completed_at.is_not(None),
        Card.completed_at >= since,
    )
    rows = (await session.execute(stmt)).all()
    if not rows:
        return None
    deltas = [(c - cr).total_seconds() / 3600 for cr, c in rows if c and cr]
    return round(sum(deltas) / len(deltas), 1) if deltas else None


async def throughput_by_day(session: AsyncSession, board_id: int, days: int = 14) -> list[dict]:
    """Number of cards completed per day (throughput) — for the flow chart."""
    since = datetime.utcnow() - timedelta(days=days)
    stmt = (
        select(func.date(Card.completed_at).label("day"), func.count(Card.id).label("cnt"))
        .where(Card.board_id == board_id, Card.completed_at.is_not(None), Card.completed_at >= since)
        .group_by(func.date(Card.completed_at))
        .order_by(func.date(Card.completed_at))
    )
    return [{"day": str(day), "count": cnt} for day, cnt in (await session.execute(stmt)).all()]


async def bottleneck_by_list(session: AsyncSession, board_id: int, days: int = 30) -> list[dict]:
    """Average time (hours) cards stay in each column — bottleneck analysis.

    The difference between consecutive CardMovements is the time spent in that `from_list`.
    """
    since = datetime.utcnow() - timedelta(days=days)
    # Fetch all movements belonging to the board, ordered by card and then by time.
    stmt = (
        select(CardMovement.card_id, CardMovement.from_list_id, CardMovement.to_list_id, CardMovement.moved_at)
        .join(Card, Card.id == CardMovement.card_id)
        .where(Card.board_id == board_id, CardMovement.moved_at >= since)
        .order_by(CardMovement.card_id, CardMovement.moved_at)
    )
    rows = (await session.execute(stmt)).all()

    # list_id → column name — ONLY columns that currently have cards.
    # Empty columns (e.g. Review/Done that no longer have cards) should not appear in the bottleneck chart;
    # even if a card passed through there in the past, we don't show it if there's no task now.
    all_lists = (
        await session.scalars(
            select(BoardList).where(BoardList.board_id == board_id).order_by(BoardList.position)
        )
    ).all()
    lists = {}
    for l in all_lists:
        cnt = await session.scalar(
            select(func.count(Card.id)).where(Card.list_id == l.id, Card.is_archived.is_(False))
        )
        if cnt and cnt > 0:
            lists[l.id] = l.name

    # From the consecutive movements per card, accumulate the time spent in each column
    durations: dict[int, list[float]] = {}
    by_card: dict[int, list] = {}
    for card_id, from_id, to_id, moved_at in rows:
        by_card.setdefault(card_id, []).append((to_id, moved_at))

    for moves in by_card.values():
        for i in range(len(moves) - 1):
            list_id, entered_at = moves[i]
            _, left_at = moves[i + 1]
            hours = (left_at - entered_at).total_seconds() / 3600
            durations.setdefault(list_id, []).append(hours)

    result = []
    for list_id, name in lists.items():
        vals = durations.get(list_id, [])
        avg = round(sum(vals) / len(vals), 1) if vals else 0.0
        result.append({"list": name, "avg_hours": avg, "samples": len(vals)})
    return result


async def workload_by_user(session: AsyncSession, board_id: int) -> list[dict]:
    """Number of open (uncompleted) cards per assignee — workload balance."""
    from src.db.models import CardAssignee, User

    stmt = (
        select(User.full_name, func.count(Card.id))
        .join(CardAssignee, CardAssignee.user_id == User.id)
        .join(Card, Card.id == CardAssignee.card_id)
        .where(Card.board_id == board_id, Card.completed_at.is_(None), Card.is_archived.is_(False))
        .group_by(User.id)
        .order_by(func.count(Card.id).desc())
    )
    return [{"user": name, "open_cards": cnt} for name, cnt in (await session.execute(stmt)).all()]
