"""Helper that sends notifications to Telegram — independent of the bot process.

Both the web app (when a card is assigned) and the bot (dashboard image) use this.
It makes HTTP requests directly to the Telegram Bot API.
"""
from __future__ import annotations

import logging

import httpx

from src.config import settings

log = logging.getLogger(__name__)
_API = f"https://api.telegram.org/bot{settings.bot_token}"


async def send_message(chat_id: str | int, text: str) -> bool:
    """Sends a message. Returns True on success. (The result matters for the login code.)"""
    if not chat_id:
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"{_API}/sendMessage",
                json={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            )
            return bool(r.json().get("ok"))
    except Exception as exc:  # even if the notification fails, the main operation must not break
        log.warning("Telegram sendMessage failed: %s", exc)
        return False


async def send_photo(chat_id: str | int, photo: bytes, caption: str | None = None) -> None:
    if not chat_id:
        return
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            data = {"chat_id": str(chat_id)}
            if caption:
                data["caption"] = caption
                data["parse_mode"] = "HTML"
            await client.post(
                f"{_API}/sendPhoto",
                data=data,
                files={"photo": ("dashboard.png", photo, "image/png")},
            )
    except Exception as exc:
        log.warning("Telegram sendPhoto failed: %s", exc)


def _fmt_due(due) -> str:
    return due.strftime("%Y-%m-%d %H:%M") if due else "—"


async def notify_assignment(
    assignee_tid: int | None,
    card_title: str,
    priority: str,
    due_date,
    board_name: str,
    board_id: int,
) -> None:
    """When a card is assigned to a user: notify both them (DM) and the channel.
    The message shows Title, Priority, and Due date."""
    details = (
        f"<b>{card_title}</b>\n"
        f"Priority: {priority.capitalize()}\n"
        f"Due date: {_fmt_due(due_date)}\n"
        f"Board: {board_name}"
    )
    if assignee_tid:
        await send_message(assignee_tid, f"📌 You have been assigned a new task:\n{details}")
    # Notify the channel as well
    await send_message(settings.notify_chat_id, f"📌 Task assigned:\n{details}")
