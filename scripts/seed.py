"""Demo data — so that a meaningful board and statistics appear in the browser right away.

To run:  python -m scripts.seed
If you run it again, it skips the existing 'demo' board (does not create duplicates).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from sqlalchemy import select

from src.db.base import async_session, init_db
from src.db.models import (
    Board,
    BoardList,
    Card,
    CardAssignee,
    CardMovement,
    Priority,
    User,
)
from src.services import board_service

NOW = datetime.utcnow()


async def main() -> None:
    await init_db()
    async with async_session() as s:
        # stop if it has already been run
        if await s.scalar(select(Board).where(Board.name == "Marketing Plan")):
            print("Demo already exists - skipping.")
            return

        # users
        aygun = User(telegram_id=1001, username="aygun", full_name="Aygun Mammadova")
        rashad = User(telegram_id=1002, username="rashad", full_name="Rashad Aliyev")
        s.add_all([aygun, rashad])
        await s.flush()

        board = await board_service.create_board(s, owner_id=aygun.id, name="Marketing Plan")
        lists = list(
            (await s.scalars(select(BoardList).where(BoardList.board_id == board.id).order_by(BoardList.position))).all()
        )
        todo, doing, review, done = lists  # standard 4 columns

        def add_card(title, lst, created_days_ago, priority=Priority.medium, assignee=None):
            c = Card(
                board_id=board.id, list_id=lst.id, title=title, priority=priority,
                created_by=aygun.id, created_at=NOW - timedelta(days=created_days_ago),
            )
            s.add(c)
            return c

        # open cards (in various columns)
        c1 = add_card("Social media campaign", doing, 5, Priority.high)
        c2 = add_card("Logo redesign", review, 8, Priority.medium)
        c3 = add_card("Ad budget report", todo, 2, Priority.urgent)
        c4 = add_card("Email templates", doing, 3, Priority.low)
        await s.flush()

        # assignee assignments
        s.add_all([
            CardAssignee(card_id=c1.id, user_id=rashad.id),
            CardAssignee(card_id=c2.id, user_id=aygun.id),
            CardAssignee(card_id=c4.id, user_id=rashad.id),
        ])

        # movement history (for open cards) — for bottleneck analytics
        s.add_all([
            CardMovement(card_id=c1.id, from_list_id=None, to_list_id=todo.id, moved_by=aygun.id, moved_at=NOW - timedelta(days=5)),
            CardMovement(card_id=c1.id, from_list_id=todo.id, to_list_id=doing.id, moved_by=rashad.id, moved_at=NOW - timedelta(days=3)),
            CardMovement(card_id=c2.id, from_list_id=None, to_list_id=todo.id, moved_by=aygun.id, moved_at=NOW - timedelta(days=8)),
            CardMovement(card_id=c2.id, from_list_id=todo.id, to_list_id=review.id, moved_by=aygun.id, moved_at=NOW - timedelta(days=4)),
        ])

        # completed cards (for throughput + cycle-time) — spread across recent days
        for i, days in enumerate([1, 2, 2, 4, 6, 7]):
            created = NOW - timedelta(days=days + 3)
            completed = NOW - timedelta(days=days)
            cc = Card(
                board_id=board.id, list_id=done.id, title=f"Completed task #{i+1}",
                priority=Priority.medium, created_by=aygun.id, created_at=created, completed_at=completed,
            )
            s.add(cc)
            await s.flush()
            s.add_all([
                CardMovement(card_id=cc.id, from_list_id=None, to_list_id=todo.id, moved_by=aygun.id, moved_at=created),
                CardMovement(card_id=cc.id, from_list_id=todo.id, to_list_id=doing.id, moved_by=rashad.id, moved_at=created + timedelta(days=1)),
                CardMovement(card_id=cc.id, from_list_id=doing.id, to_list_id=done.id, moved_by=rashad.id, moved_at=completed),
            ])

        await s.commit()
        print(f"OK: demo ready - board #{board.id} 'Marketing Plan', 2 users, 10 cards.")


if __name__ == "__main__":
    asyncio.run(main())
