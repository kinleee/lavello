"""Request/response models for the web API (pydantic)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from src.db.models import Priority


class UserCreate(BaseModel):
    full_name: str
    username: str | None = None
    telegram_id: int | None = None  # chat_id — used to send notifications


class UserUpdate(BaseModel):
    full_name: str | None = None
    username: str | None = None
    telegram_id: int | None = None
    clear_telegram: bool = False
    is_admin: bool | None = None


class BoardCreate(BaseModel):
    name: str
    description: str | None = None
    actor_id: int | None = None  # who creates it (if absent, the system user)


class BoardUpdate(BaseModel):
    name: str


class ListCreate(BaseModel):
    board_id: int
    name: str
    actor_id: int | None = None


class ListUpdate(BaseModel):
    name: str | None = None
    is_done: bool | None = None  # is this a 'completion column'? (for statistics)
    actor_id: int | None = None


class ListReorder(BaseModel):
    list_ids: list[int]  # new order of the statuses (ids from left to right)
    actor_id: int | None = None


class CardCreate(BaseModel):
    board_id: int
    list_id: int
    title: str
    description: str | None = None
    priority: Priority = Priority.medium
    due_date: datetime | None = None
    actor_id: int | None = None


class CardMove(BaseModel):
    to_list_id: int
    actor_id: int | None = None


class CardUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: Priority | None = None
    due_date: datetime | None = None
    clear_due: bool = False
    # None → assignees are unchanged. If a list is given → assignees are reconciled to this list
    # (newly added ones are notified on Save).
    assignee_ids: list[int] | None = None
    actor_id: int | None = None


class CardAssign(BaseModel):
    user_id: int
    actor_id: int | None = None
