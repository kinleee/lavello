"""Board and list (column) operations."""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import ActivityLog, Board, BoardList, Card, CardMovement, BoardMember

# Default columns created with a new board (user-visible name — in English)
DEFAULT_LISTS = [
    ("To Do", 0, False),
    ("In Progress", 1, False),
    ("Review", 2, False),
    ("Done", 3, True),  # is_done_column=True → completion column
]


async def create_board(session: AsyncSession, owner_id: int, name: str, description: str | None = None) -> Board:
    board = Board(name=name, description=description, owner_id=owner_id)
    session.add(board)
    await session.flush()  # board.id is needed

    for list_name, pos, is_done in DEFAULT_LISTS:
        session.add(BoardList(board_id=board.id, name=list_name, position=pos, is_done_column=is_done))
    session.add(BoardMember(board_id=board.id, user_id=owner_id, role="admin"))

    await session.commit()
    await session.refresh(board)
    return board


async def list_boards_for_user(session: AsyncSession, user_id: int) -> list[Board]:
    stmt = (
        select(Board)
        .join(BoardMember, BoardMember.board_id == Board.id)
        .where(BoardMember.user_id == user_id, Board.is_archived.is_(False))
        .order_by(Board.created_at.desc())
    )
    return list((await session.scalars(stmt)).all())


async def rename_board(session: AsyncSession, board_id: int, name: str) -> Board:
    board = await session.get(Board, board_id)
    if board is None:
        raise ValueError("Board not found")
    board.name = name
    await session.commit()
    await session.refresh(board)
    return board


async def delete_board(session: AsyncSession, board_id: int) -> None:
    board = await session.get(Board, board_id)
    if board is None:
        return
    await session.delete(board)  # lists/cards are deleted via cascade
    await session.commit()


async def get_lists(session: AsyncSession, board_id: int) -> list[BoardList]:
    stmt = select(BoardList).where(BoardList.board_id == board_id).order_by(BoardList.position)
    return list((await session.scalars(stmt)).all())


async def create_list(session: AsyncSession, board_id: int, name: str, actor_id: int) -> BoardList:
    """Adds a new status (column) to the board — appended at the end. Recorded in the history."""
    max_pos = await session.scalar(
        select(func.max(BoardList.position)).where(BoardList.board_id == board_id)
    )
    new_pos = 0 if max_pos is None else max_pos + 1
    lst = BoardList(board_id=board_id, name=name, position=new_pos)
    session.add(lst)
    await session.flush()  # lst.id is needed
    session.add(ActivityLog(
        board_id=board_id, user_id=actor_id, action="list_created",
        details=json.dumps({"list_id": lst.id, "name": name}),
    ))
    await session.commit()
    await session.refresh(lst)
    return lst


async def _sync_completed_for_list(session: AsyncSession, lst: BoardList) -> None:
    """When a status's 'completion column' flag changes, adjusts the `completed_at`
    of the cards CURRENTLY in that column (so statistics stay correct).
    - marked done  → for cards with empty completed_at, write the column-entry time (or now if unavailable)
    - done removed → reset completed_at (no longer counted as completed)
    """
    cards = list((await session.scalars(
        select(Card).where(Card.list_id == lst.id, Card.is_archived.is_(False))
    )).all())
    for c in cards:
        if lst.is_done_column:
            if c.completed_at is None:
                entered = await session.scalar(
                    select(func.max(CardMovement.moved_at)).where(
                        CardMovement.card_id == c.id, CardMovement.to_list_id == lst.id
                    )
                )
                c.completed_at = entered or datetime.utcnow()
        else:
            c.completed_at = None


async def update_list(
    session: AsyncSession,
    list_id: int,
    actor_id: int,
    *,
    name: str | None = None,
    is_done: bool | None = None,
) -> BoardList:
    """Updates the status's name and/or its 'completion column' flag.
    When is_done changes, the completed_at of existing cards is synchronized."""
    lst = await session.get(BoardList, list_id)
    if lst is None:
        raise ValueError("Status (list) not found")

    changed: dict = {"list_id": list_id}
    if name is not None and name != lst.name:
        lst.name = name
        changed["name"] = name
    if is_done is not None and is_done != lst.is_done_column:
        lst.is_done_column = is_done
        await _sync_completed_for_list(session, lst)
        changed["is_done"] = is_done

    if len(changed) > 1:  # if anything other than list_id changed
        session.add(ActivityLog(
            board_id=lst.board_id, user_id=actor_id, action="list_updated",
            details=json.dumps(changed),
        ))
    await session.commit()
    await session.refresh(lst)
    return lst


async def reorder_lists(
    session: AsyncSession, board_id: int, ordered_ids: list[int], actor_id: int
) -> None:
    """Reorders the statuses as 0..N-1 according to the given sequence.
    Only lists belonging to that board are modified (protects against id spoofing). Recorded in the history."""
    lists = list(
        (await session.scalars(select(BoardList).where(BoardList.board_id == board_id))).all()
    )
    by_id = {lst.id: lst for lst in lists}
    applied = []
    pos = 0
    for lid in ordered_ids:
        lst = by_id.get(lid)
        if lst is not None:
            lst.position = pos
            applied.append(lid)
            pos += 1
    if applied:
        session.add(ActivityLog(
            board_id=board_id, user_id=actor_id, action="list_reordered",
            details=json.dumps({"order": applied}),
        ))
    await session.commit()


async def delete_list(session: AsyncSession, list_id: int, actor_id: int) -> None:
    """Deletes the status. Only an EMPTY status that has never been used in the history can be deleted —
    otherwise cards/movement history (and statistics) would be lost, so it's blocked."""
    lst = await session.get(BoardList, list_id)
    if lst is None:
        raise ValueError("Status not found")

    card_cnt = await session.scalar(
        select(func.count(Card.id)).where(Card.list_id == list_id)
    )
    if card_cnt:
        raise ValueError("This status has cards — move or delete the cards first.")

    mv_cnt = await session.scalar(
        select(func.count(CardMovement.id)).where(
            (CardMovement.to_list_id == list_id) | (CardMovement.from_list_id == list_id)
        )
    )
    if mv_cnt:
        raise ValueError("This status has been used in the history — it cannot be deleted (statistics are preserved).")

    board_id, name = lst.board_id, lst.name
    await session.delete(lst)
    session.add(ActivityLog(
        board_id=board_id, user_id=actor_id, action="list_deleted",
        details=json.dumps({"list_id": list_id, "name": name}),
    ))
    await session.commit()
