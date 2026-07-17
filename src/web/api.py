"""REST API — the browser Trello UI reads from and writes to here."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select

from src.db.base import async_session
from src.db.models import Attachment, Board, BoardList, Card, CardAssignee, User
from src.services import attachment_service, board_service, card_service, stats_service, user_service
from src.services.notifier import notify_assignment
from src.web.auth import read_session_user_id
from src.web.schemas import (
    BoardCreate,
    BoardUpdate,
    CardAssign,
    CardCreate,
    CardMove,
    CardUpdate,
    ListCreate,
    ListReorder,
    ListUpdate,
    UserCreate,
    UserUpdate,
)

router = APIRouter(prefix="/api")


def _user_dict(u: User) -> dict:
    return {
        "id": u.id,
        "full_name": u.full_name,
        "username": u.username,
        "telegram_id": u.telegram_id,
        "linked": u.telegram_id is not None,
        "is_admin": u.is_admin,
        "is_active": u.is_active,
    }


# ---------- users ----------
@router.get("/users")
async def get_users(include_inactive: bool = False):
    async with async_session() as s:
        users = await user_service.list_users(s, include_inactive=include_inactive)
        return [_user_dict(u) for u in users]


@router.post("/users")
async def create_user(payload: UserCreate):
    async with async_session() as s:
        # warn if a user with the same telegram_id already exists
        if payload.telegram_id is not None:
            dup = await s.scalar(select(User).where(User.telegram_id == payload.telegram_id))
            if dup is not None:
                raise HTTPException(400, f"This Telegram ID is already used by '{dup.full_name}'.")
        u = await user_service.create_user(
            s, full_name=payload.full_name.strip(), username=payload.username, telegram_id=payload.telegram_id
        )
        return {"id": u.id, "full_name": u.full_name}


@router.patch("/users/{user_id}")
async def edit_user(user_id: int, payload: UserUpdate):
    async with async_session() as s:
        # if telegram_id is changing, check that it isn't used by someone else
        if payload.telegram_id is not None and not payload.clear_telegram:
            dup = await s.scalar(
                select(User).where(User.telegram_id == payload.telegram_id, User.id != user_id)
            )
            if dup is not None:
                raise HTTPException(400, f"This Telegram ID is already used by '{dup.full_name}'.")
        try:
            u = await user_service.update_user(
                s,
                user_id,
                full_name=payload.full_name.strip() if payload.full_name else None,
                username=payload.username,
                telegram_id=payload.telegram_id,
                clear_telegram=payload.clear_telegram,
                is_admin=payload.is_admin,
            )
        except ValueError as e:
            raise HTTPException(404, str(e))
        return _user_dict(u)


@router.delete("/users/{user_id}")
async def deactivate_user(user_id: int, request: Request):
    # do not allow deactivating yourself (to avoid getting locked out)
    if read_session_user_id(request) == user_id:
        raise HTTPException(400, "You cannot remove your own account.")
    async with async_session() as s:
        await user_service.set_active(s, user_id, False)
        return {"ok": True}


@router.post("/users/{user_id}/activate")
async def activate_user(user_id: int):
    async with async_session() as s:
        await user_service.set_active(s, user_id, True)
        return {"ok": True}


# ---------- boards ----------
@router.get("/boards")
async def get_boards():
    async with async_session() as s:
        boards = list((await s.scalars(select(Board).where(Board.is_archived.is_(False)))).all())
        return [{"id": b.id, "name": b.name} for b in boards]


@router.post("/boards")
async def create_board(payload: BoardCreate):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, payload.actor_id)
        board = await board_service.create_board(s, owner_id=actor, name=payload.name, description=payload.description)
        return {"id": board.id, "name": board.name}


@router.patch("/boards/{board_id}")
async def rename_board(board_id: int, payload: BoardUpdate):
    async with async_session() as s:
        board = await board_service.rename_board(s, board_id, payload.name.strip())
        return {"id": board.id, "name": board.name}


@router.delete("/boards/{board_id}")
async def delete_board(board_id: int):
    async with async_session() as s:
        await board_service.delete_board(s, board_id)
        return {"ok": True}


@router.get("/boards/{board_id}/full")
async def board_full(board_id: int):
    """The board's columns + cards + assignees — used to render the UI."""
    async with async_session() as s:
        board = await s.get(Board, board_id)
        if board is None:
            raise HTTPException(404, "Board not found")

        # fetch assignee names in a single query
        assignee_rows = (
            await s.execute(
                select(CardAssignee.card_id, User.id, User.full_name)
                .join(User, User.id == CardAssignee.user_id)
                .join(Card, Card.id == CardAssignee.card_id)
                .where(Card.board_id == board_id)
            )
        ).all()
        assignees_by_card: dict[int, list] = {}
        for card_id, uid, name in assignee_rows:
            assignees_by_card.setdefault(card_id, []).append({"id": uid, "full_name": name})

        # fetch attachment counts in a single query
        att_rows = (
            await s.execute(
                select(Attachment.card_id, Attachment.id, Attachment.filename)
                .join(Card, Card.id == Attachment.card_id)
                .where(Card.board_id == board_id)
            )
        ).all()
        atts_by_card: dict[int, list] = {}
        for card_id, aid, fname in att_rows:
            atts_by_card.setdefault(card_id, []).append({"id": aid, "filename": fname})

        lists_out = []
        for lst in await board_service.get_lists(s, board_id):
            cards = await card_service.get_cards_in_list(s, lst.id)
            lists_out.append(
                {
                    "id": lst.id,
                    "name": lst.name,
                    "is_done": lst.is_done_column,
                    "wip_limit": lst.wip_limit,
                    "cards": [
                        {
                            "id": c.id,
                            "title": c.title,
                            "description": c.description,
                            "priority": c.priority.value,
                            "due_date": c.due_date.isoformat() if c.due_date else None,
                            "completed": c.completed_at is not None,
                            "assignees": assignees_by_card.get(c.id, []),
                            "attachments": atts_by_card.get(c.id, []),
                        }
                        for c in cards
                    ],
                }
            )
        return {"id": board.id, "name": board.name, "lists": lists_out}


# ---------- statuses (list / column) ----------
@router.post("/lists")
async def create_list(payload: ListCreate):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, payload.actor_id)
        lst = await board_service.create_list(s, payload.board_id, payload.name.strip(), actor)
        return {"id": lst.id, "name": lst.name, "is_done": lst.is_done_column}


@router.patch("/lists/{list_id}")
async def update_list(list_id: int, payload: ListUpdate):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, payload.actor_id)
        try:
            lst = await board_service.update_list(
                s,
                list_id,
                actor,
                name=payload.name.strip() if payload.name is not None else None,
                is_done=payload.is_done,
            )
        except ValueError as e:
            raise HTTPException(404, str(e))
        return {"id": lst.id, "name": lst.name, "is_done": lst.is_done_column}


@router.post("/boards/{board_id}/lists/reorder")
async def reorder_lists(board_id: int, payload: ListReorder):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, payload.actor_id)
        await board_service.reorder_lists(s, board_id, payload.list_ids, actor)
        return {"ok": True}


@router.delete("/lists/{list_id}")
async def delete_list(list_id: int, actor_id: int | None = None):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, actor_id)
        try:
            await board_service.delete_list(s, list_id, actor)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}


# ---------- cards ----------
@router.post("/cards")
async def create_card(payload: CardCreate):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, payload.actor_id)
        card = await card_service.create_card(
            s,
            board_id=payload.board_id,
            list_id=payload.list_id,
            title=payload.title,
            created_by=actor,
            description=payload.description,
            priority=payload.priority,
            due_date=payload.due_date,
        )
        return {"id": card.id}


@router.post("/cards/{card_id}/move")
async def move_card(card_id: int, payload: CardMove):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, payload.actor_id)
        await card_service.move_card(s, card_id, payload.to_list_id, moved_by=actor)
        return {"ok": True}


@router.patch("/cards/{card_id}")
async def update_card(card_id: int, payload: CardUpdate):
    """Saves the card. If assignee_ids is given, reconciles the assignees and
    sends a notification to NEWLY added ones (the notification happens right here — on Save)."""
    notify_targets: list[tuple[int | None, str, str, object, str, int]] = []
    async with async_session() as s:
        await card_service.update_card(
            s,
            card_id,
            title=payload.title,
            description=payload.description,
            priority=payload.priority,
            due_date=payload.due_date,
            clear_due=payload.clear_due,
        )

        if payload.assignee_ids is not None:
            actor = await user_service.resolve_actor(s, payload.actor_id)
            current = set(
                (await s.scalars(select(CardAssignee.user_id).where(CardAssignee.card_id == card_id))).all()
            )
            desired = set(payload.assignee_ids)
            for uid in desired - current:  # newly added
                await card_service.assign_user(s, card_id, uid, by_user=actor)
            for uid in current - desired:  # removed
                await card_service.unassign_user(s, card_id, uid, by_user=actor)

            # collect notification data (only for the newly added ones)
            card = await s.get(Card, card_id)
            board = await s.get(Board, card.board_id) if card else None
            for uid in desired - current:
                u = await s.get(User, uid)
                if u and card and board:
                    notify_targets.append(
                        (u.telegram_id, card.title, card.priority.value, card.due_date, board.name, board.id)
                    )

    # send notifications outside the session
    for tid, title, priority, due, board_name, bid in notify_targets:
        await notify_assignment(tid, title, priority, due, board_name, bid)
    return {"ok": True}


@router.post("/cards/{card_id}/assign")
async def assign_card(card_id: int, payload: CardAssign):
    """Assigns a user (does NOT send a notification — notifications go out only when the card is Saved)."""
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, payload.actor_id)
        await card_service.assign_user(s, card_id, payload.user_id, by_user=actor)
        return {"ok": True}


@router.delete("/cards/{card_id}/assignees/{user_id}")
async def unassign_card(card_id: int, user_id: int, actor_id: int | None = None):
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, actor_id)
        await card_service.unassign_user(s, card_id, user_id, by_user=actor)
        return {"ok": True}


@router.delete("/cards/{card_id}")
async def delete_card(card_id: int):
    async with async_session() as s:
        await card_service.delete_card(s, card_id)
        return {"ok": True}


# ---------- attachments ----------
@router.post("/cards/{card_id}/attachments")
async def upload_attachment(card_id: int, file: UploadFile = File(...), actor_id: int | None = Form(None)):
    content = await file.read()
    async with async_session() as s:
        actor = await user_service.resolve_actor(s, actor_id)
        att = await attachment_service.save_attachment(
            s, card_id, file.filename or "file", content, file.content_type, uploaded_by=actor
        )
        return {"id": att.id, "filename": att.filename, "size": att.size}


@router.get("/attachments/{attachment_id}")
async def download_attachment(attachment_id: int, inline: bool = False):
    """Returns the file. If `inline=1` is given, it is sent with
    Content-Disposition: inline for display in the browser (without downloading) — for image/pdf preview."""
    async with async_session() as s:
        att = await attachment_service.get(s, attachment_id)
        if att is None:
            raise HTTPException(404, "File not found")
        file_path = attachment_service.UPLOAD_DIR / att.stored_name
        if not file_path.exists():
            raise HTTPException(404, "File does not exist on disk")
        return FileResponse(
            path=file_path,
            filename=att.filename,
            media_type=att.content_type or "application/octet-stream",
            content_disposition_type="inline" if inline else "attachment",
        )


@router.delete("/attachments/{attachment_id}")
async def remove_attachment(attachment_id: int):
    async with async_session() as s:
        await attachment_service.delete(s, attachment_id)
        return {"ok": True}


# ---------- statistics ----------
@router.get("/boards/{board_id}/stats")
async def board_stats(board_id: int):
    async with async_session() as s:
        return await stats_service.full_stats(s, board_id)
