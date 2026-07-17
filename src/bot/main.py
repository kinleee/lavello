"""Telegram bot — does ONLY two things:

  1. /start  → registers the user (stores telegram_id so notifications can be sent to them)
  2. /dashboard [board_id]  → sends the stats dashboard as a PNG image to the channel/chat

Task management (board/card/movement) is handled in the web panel.
When a card is assigned, the notification is sent by the web side (src/services/notifier.py).
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, Message
from sqlalchemy import select

from src.config import settings
from src.db.base import async_session, init_db
from src.db.models import Board, User
from src.services import chart_render, stats_service

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()


@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    u = message.from_user
    async with async_session() as s:
        user = await s.scalar(select(User).where(User.telegram_id == u.id))
        if user is None:
            s.add(User(telegram_id=u.id, username=u.username, full_name=u.full_name,
                       is_admin=u.id in settings.admin_ids))
            await s.commit()
    await message.answer(
        "✅ You are registered! You will now receive notifications for tasks assigned to you.\n\n"
        f"🌐 Board: {settings.web_base_url}\n"
        "📊 For a stats image: /dashboard"
    )


@dp.message(Command("dashboard"))
async def cmd_dashboard(message: Message, command: CommandObject) -> None:
    """Sends the dashboard as a PNG. Usage: /dashboard [board_id]"""
    async with async_session() as s:
        board_id = None
        if command.args and command.args.strip().isdigit():
            board_id = int(command.args.strip())
        else:
            first = await s.scalar(select(Board).where(Board.is_archived.is_(False)).order_by(Board.id))
            board_id = first.id if first else None

        if board_id is None:
            await message.answer("No boards yet. Create one in the web panel.")
            return

        board = await s.get(Board, board_id)
        stats = await stats_service.full_stats(s, board_id)

    png = await chart_render.render_dashboard(board.name, stats)
    await message.answer_photo(
        BufferedInputFile(png, filename="dashboard.png"),
        caption=f"📊 <b>{board.name}</b> — analytics",
        parse_mode="HTML",
    )


async def main() -> None:
    await init_db()
    bot = Bot(token=settings.bot_token)
    logging.info("Bot started (notifications + dashboard).")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
