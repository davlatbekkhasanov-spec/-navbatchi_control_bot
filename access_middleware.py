from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

import config
from employee_registry import is_team_member


class TeamAccessMiddleware(BaseMiddleware):
    """Faqat jamoa a'zolari botdan foydalanishi mumkin."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = None
        reply_target = None
        if isinstance(event, Message) and event.from_user:
            user = event.from_user
            reply_target = event
        elif isinstance(event, CallbackQuery) and event.from_user:
            user = event.from_user
            reply_target = event.message

        if not user:
            return await handler(event, data)

        extra = frozenset(config.ADMIN_IDS)
        if is_team_member(user.id, extra_admin_ids=extra):
            return await handler(event, data)

        text = (
            "⛔ <b>Этот бот только для членов команды.</b>\n\n"
            "Если вы в команде, отправьте администратору свой Telegram ID."
        )
        if reply_target:
            await reply_target.answer(text, parse_mode="HTML")
        elif isinstance(event, CallbackQuery):
            await event.answer("⛔ Только для членов команды", show_alert=True)
        return None
