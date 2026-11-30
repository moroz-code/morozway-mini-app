from datetime import datetime, timezone

import aiosqlite
import logging

logger = logging.getLogger(__name__)
from bot.database import DB_PATH, revoke_referral_reward


def chat_member_status_value(member_or_status) -> str:
    """Normalize aiogram str-enum statuses and plain test/string values."""
    status = getattr(member_or_status, "status", member_or_status)
    value = getattr(status, "value", status)
    return str(value).lower().rsplit(".", 1)[-1]


def is_chat_member(member) -> bool:
    status = chat_member_status_value(member)
    return status in ("member", "administrator", "creator") or (
        status == "restricted" and bool(getattr(member, "is_member", False))
    )


async def add_required_chat(chat_id, title, invite_link, chat_type="channel"):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO required_chats
            (chat_id, title, invite_link, chat_type, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                title = excluded.title,
                invite_link = excluded.invite_link,
                chat_type = excluded.chat_type,
                is_active = 1
        """, (
            chat_id,
            title,
            invite_link,
            chat_type,
            datetime.now(timezone.utc).isoformat()
        ))
        await db.commit()


async def remove_required_chat(chat_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM required_chats WHERE chat_id = ?",
            (chat_id,)
        )
        await db.commit()


async def set_chat_active(chat_id, active):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE required_chats SET is_active = ? WHERE chat_id = ?",
            (1 if active else 0, chat_id)
        )
        await db.commit()


async def get_required_chats():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT chat_id, title, invite_link, chat_type
            FROM required_chats
            WHERE is_active = 1
            ORDER BY id
        """)
        return await cursor.fetchall()


async def get_all_required_chats():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT chat_id, title, invite_link, chat_type, is_active
            FROM required_chats
            ORDER BY id
        """)
        return await cursor.fetchall()


async def check_user_subscriptions(bot, user_id):
    chats = await get_required_chats()
    missing = []
    check_errors = []

    for chat_id, title, invite_link, chat_type in chats:
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            status = str(getattr(member, "status", "")).lower()
            subscribed = status in ("member", "administrator", "creator") or (
                status == "restricted" and bool(getattr(member, "is_member", False))
            )
            if not subscribed:
                missing.append((title, invite_link))
        except Exception as exc:
            logger.exception(
                "Не удалось проверить подписку: user_id=%s chat_id=%s",
                user_id, chat_id
            )
            check_errors.append(type(exc).__name__)
            missing.append((title, invite_link))

    # Never revoke rewards on a Telegram API/network error: only a confirmed
    # membership failure is sufficient evidence of an unsubscribe.
    if missing and not check_errors:
        await revoke_referral_reward(
            user_id,
            "Подтверждена отписка от обязательной подписки: "
            + ", ".join(title for title, _link in missing),
        )
    return missing

async def inspect_user_subscriptions(bot, user_id: int) -> dict:
    chats = await get_required_chats()
    missing = []
    errors = []
    statuses = {}
    allowed_statuses = {"member", "administrator", "creator"}

    for chat_id, title, invite_link, chat_type in chats:
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            status_val = str(getattr(member, "status", "")).lower()
            is_member_flag = bool(getattr(member, "is_member", False))
            statuses[chat_id] = status_val
            subscribed = status_val in allowed_statuses or (
                status_val == "restricted" and is_member_flag
            )
            if not subscribed:
                missing.append((title, invite_link))
        except Exception as exc:
            logger.exception(
                "Ошибка проверки подписки: user_id=%s chat_id=%s",
                user_id,
                chat_id,
            )
            statuses[chat_id] = "error"
            errors.append({"chat_id": chat_id, "title": title, "error": type(exc).__name__})
            missing.append((title, invite_link))

    return {
        "missing": missing,
        "errors": errors,
        "statuses": statuses,
    }
