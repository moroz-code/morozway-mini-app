import asyncio
import logging
import os
import io
import aiohttp

from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart, Command
from aiogram import F
from aiogram.filters.command import CommandObject
from aiogram.types import (
    Message, CallbackQuery, ChatJoinRequest, ChatMemberUpdated,
    WebAppInfo, InputMediaPhoto, BufferedInputFile,
    InlineKeyboardMarkup, InlineKeyboardButton
)

from bot.runtime import set_polling_active, is_polling_active
from bot.database import (
    set_user_frozen,
    init_db, register_user,
    set_app_setting, get_app_setting,
    is_user_blocked, is_user_frozen, block_user, unblock_user, get_user_brief,
    revoke_referral_reward, get_referral_tree, list_fraud_reports
)
from bot.subscriptions import (
    get_required_chats,
    get_all_required_chats,
    add_required_chat,
    remove_required_chat,
    set_chat_active,
    check_user_subscriptions,
    is_chat_member,
    chat_member_status_value,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в .env")


def is_admin(message: Message) -> bool:
    """Единая проверка прав администратора для команд основного бота."""
    user = getattr(message, "from_user", None)
    return bool(user and ADMIN_ID and user.id == ADMIN_ID)


bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

from bot.admin_panel import admin_router
from bot.tasks_admin import tasks_admin_router
from bot.api import start_api, ALLOWED_ORIGINS
from bot.extended_db import (
    complete_direct_task,
    create_submission, mark_submission_failed,
    get_pending_task_submission, add_pending_task_submission_photo,
    clear_pending_task_submission,
)

dp.include_router(admin_router)
dp.include_router(tasks_admin_router)

MINI_APP_URL = "https://moroz-code.github.io/morozway-mini-app/app/"

async def join_channel_ready():
    chats = await get_required_chats()
    if not chats:
        return False
    link = await get_app_setting("join_link")
    if not link:
        return True
    return any(chat[2] == link for chat in chats)


async def show_access(chat_id: int, user_id: int):
    if await is_user_blocked(user_id):
        await bot.send_message(
            chat_id,
            "🚫 Ваш аккаунт заблокирован.\n"
            "Если считаете, что это ошибка — напишите в поддержку: /support"
        )
        return

    if not await get_required_chats() and not await get_app_setting("join_link"):
        await bot.send_message(
            chat_id,
            "Доступ временно закрыт: владелец ещё не настроил обязательные каналы. Попробуй позже."
        )
        return

    if not await join_channel_ready():
        title = await get_app_setting("join_title") or "Обязательный канал"
        link = await get_app_setting("join_link")
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"📢 Подать заявку: {title}", url=link)],
            [InlineKeyboardButton(text="🔄 Проверить подписку", callback_data="check_subscriptions")]
        ])
        await bot.send_message(
            chat_id,
            "⏳ Подай заявку на вступление в обязательный канал. "
            "После одобрения нажми «Проверить подписку».",
            reply_markup=keyboard
        )
        return

    missing = await check_user_subscriptions(bot, user_id)

    if missing:
        buttons = [
            [InlineKeyboardButton(text=f"📢 {title}", url=link)]
            for title, link in missing
        ]
        buttons.append([
            InlineKeyboardButton(
                text="🔄 Проверить подписку",
                callback_data="check_subscriptions"
            )
        ])

        await bot.send_message(
            chat_id,
            "⭐ Для доступа к Free Stars подпишись на все каналы и группы:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
        )
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(
                text="⭐ Открыть Free Stars",
                web_app=WebAppInfo(url=MINI_APP_URL)
            )
        ]]
    )

    await bot.send_message(
        chat_id,
        "✅ Подписки подтверждены.\n\n"
        "⭐ Добро пожаловать в Free Stars!\n"
        "Открой Mini App и пройди проверку безопасности для активации аккаунта.",
        reply_markup=keyboard
    )


@dp.message(CommandStart())
async def start(message: Message, command: CommandObject):
    user = message.from_user
    referral_code = None

    if command.args and command.args.startswith("ref_"):
        referral_code = command.args[4:]

    # Блокировка: заблокированный пользователь не получает доступ.
    if await is_user_blocked(user.id):
        await message.answer(
            "🚫 Ваш аккаунт заблокирован.\n"
            "Если считаете, что это ошибка — напишите в поддержку: /support"
        )
        return

    result = await register_user(
        user.id,
        user.username,
        user.first_name,
        referral_code
    )

    # Opening the bot from a task deep link completes only an active open_bot task.
    # Required-channel membership and account state are rechecked server-side.
    task_result = None
    if command.args and command.args.startswith("task_"):
        try:
            task_id = int(command.args[5:])
        except (TypeError, ValueError):
            task_id = 0
        maintenance = await get_app_setting("maintenance") or "0"
        if (
            task_id > 0
            and maintenance != "1"
            and not await is_user_frozen(user.id)
            and await join_channel_ready()
        ):
            missing_required = await check_user_subscriptions(bot, user.id)
            if not missing_required:
                task_result = await complete_direct_task(user.id, task_id, "open_bot")

    # CAPTCHA is completed inside the Mini App. The API activates the user
    # only after the challenge has been solved and subscriptions are confirmed.
    await show_access(message.chat.id, user.id)
    if task_result and task_result.get("ok") and not task_result.get("duplicate"):
        await message.answer(f"✅ Задание выполнено. Начислено: +{task_result['reward']} ⭐")


@dp.callback_query(lambda query: query.data == "check_subscriptions")
async def check_subscriptions_callback(query: CallbackQuery):
    user_id = query.from_user.id

    if await is_user_blocked(user_id):
        await query.answer("Ваш аккаунт заблокирован.", show_alert=True)
        return

    if not await get_required_chats():
        join_link = await get_app_setting("join_link")
        text = (
            "Канал ещё не зарегистрирован. Подай заявку по ссылке из предыдущего сообщения."
            if join_link
            else "Обязательные каналы ещё не настроены владельцем."
        )
        await query.answer(text, show_alert=True)
        return

    if not await join_channel_ready():
        await query.answer(
            "Канал ещё не зарегистрирован. Подай заявку и дождись её обработки.",
            show_alert=True
        )
        return

    missing = await check_user_subscriptions(bot, user_id)

    if missing:
        await query.answer(
            "Ты ещё не подписался на все каналы и группы.",
            show_alert=True
        )
        return

    await query.message.edit_text(
        "✅ Подписка проверена! Теперь можешь открыть Free Stars.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="⭐ Открыть Free Stars",
                web_app=WebAppInfo(url=MINI_APP_URL)
            )
        ]])
    )
    await query.answer()



@dp.chat_member()
async def handle_required_chat_membership(update: ChatMemberUpdated):
    """Отзывает реферальную награду при подтверждённой отписке от обязательного чата."""
    required = await get_required_chats()
    if not any(int(item[0]) == int(update.chat.id) for item in required):
        return

    old_member = update.old_chat_member
    new_member = update.new_chat_member

    if is_chat_member(old_member) and not is_chat_member(new_member):
        user_id = int(new_member.user.id)
        await revoke_referral_reward(
            user_id,
            f"Пользователь покинул обязательный чат {update.chat.title or update.chat.id}",
        )


@dp.message(Command("setjoinlink"))
async def setjoinlink(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or "|" not in parts[1]:
        await message.answer(
            "Формат:\n/setjoinlink Название | Ссылка-приглашение"
        )
        return

    title, link = [part.strip() for part in parts[1].split("|", 1)]
    if not title or not link.startswith(("https://t.me/", "https://telegram.me/")):
        await message.answer("Проверь название и ссылку.")
        return

    await set_app_setting("join_title", title)
    await set_app_setting("join_link", link)
    await message.answer(
        "✅ Ссылка для заявок сохранена.\n"
        "Теперь добавь бота администратором канала с правом приглашать пользователей."
    )


@dp.chat_join_request()
async def handle_join_request(request: ChatJoinRequest):
    saved_link = await get_app_setting("join_link")
    title = await get_app_setting("join_title")

    if not saved_link or not request.invite_link:
        return

    if request.invite_link.invite_link != saved_link:
        return

    chat = request.chat
    if chat.type not in ("channel", "group", "supergroup"):
        return

    await add_required_chat(
        chat.id,
        title or chat.title or "Обязательный канал",
        saved_link,
        chat.type
    )
    logger.info(
        "Канал для заявок сохранён: chat_id=%s user_id=%s",
        chat.id, request.from_user.id
    )


@dp.message(Command("setjoinchat"))
async def setjoinchat(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /setjoinchat ID")
        return

    try:
        chat_id = int(parts[1].strip())
    except ValueError:
        await message.answer("ID должен быть числом.")
        return

    link = await get_app_setting("join_link")
    title = await get_app_setting("join_title")
    if not link:
        await message.answer("Сначала задай ссылку командой /setjoinlink.")
        return

    try:
        chat = await bot.get_chat(chat_id)
    except Exception:
        await message.answer(
            "Не удалось найти канал или группу. Проверь ID и права бота."
        )
        return

    if chat.type not in ("channel", "group", "supergroup"):
        await message.answer("Этот ID не принадлежит каналу или группе.")
        return

    await add_required_chat(
        chat.id,
        title or chat.title or "Обязательный канал",
        link,
        chat.type
    )
    await message.answer(
        f"✅ Чат добавлен в обязательные подписки.\n"
        f"Название: {chat.title or title}\n"
        f"ID: {chat.id}\n"
        "Теперь бот сможет проверять членство пользователей."
    )


@dp.message(Command("channels"))
async def channels(message: Message):
    if not is_admin(message):
        return

    chats = await get_all_required_chats()

    if not chats:
        await message.answer("Список обязательных каналов и групп пуст.")
        return

    lines = ["📋 Обязательные подписки:\n"]

    for chat_id, title, invite_link, chat_type, is_active in chats:
        status = "🟢 Включена" if is_active else "🔴 Выключена"
        lines.append(
            f"{title}\nID: {chat_id}\nТип: {chat_type}\nСтатус: {status}\n"
        )

    await message.answer("\n".join(lines))


@dp.message(Command("addchannel"))
async def addchannel(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer(
            "Формат:\n/addchannel ID | Название | Ссылка | channel/group"
        )
        return

    values = [part.strip() for part in parts[1].split("|")]
    if len(values) not in (3, 4):
        await message.answer(
            "Формат:\n/addchannel ID | Название | Ссылка | channel/group"
        )
        return

    try:
        chat_id = int(values[0])
    except ValueError:
        await message.answer("ID чата должен быть числом.")
        return

    title, invite_link = values[1], values[2]
    chat_type = values[3].lower() if len(values) == 4 else "channel"

    if chat_type not in ("channel", "group", "supergroup"):
        await message.answer("Тип должен быть channel, group или supergroup.")
        return

    if not title or not invite_link.startswith(("https://t.me/", "https://telegram.me/")):
        await message.answer("Проверь название и ссылку.")
        return

    try:
        chat = await bot.get_chat(chat_id)
    except Exception as e:
        await message.answer(
            f"❌ Не удалось получить доступ к чату через Telegram.\nПричина: {e}\n"
            "Проверь ID и добавь бота в чат."
        )
        return

    if chat.type != chat_type:
        await message.answer(
            f"❌ Тип чата не совпадает. Telegram определил тип: {chat.type}"
        )
        return

    await add_required_chat(chat_id, title, invite_link, chat_type)
    await message.answer(
        f"✅ Добавлено: {title}\nID: {chat_id}\nТип: {chat_type}\n"
        "Теперь добавь бота администратором, чтобы он мог проверять подписки."
    )


@dp.message(Command("removechannel"))
async def removechannel(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /removechannel ID")
        return

    try:
        chat_id = int(parts[1].strip())
    except ValueError:
        await message.answer("ID должен быть числом.")
        return

    await remove_required_chat(chat_id)
    await message.answer(f"🗑 Подписка с ID {chat_id} удалена.")


@dp.message(Command("togglechannel"))
async def togglechannel(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /togglechannel ID")
        return

    try:
        chat_id = int(parts[1].strip())
    except ValueError:
        await message.answer("ID должен быть числом.")
        return

    chats = await get_all_required_chats()
    current = next((chat for chat in chats if chat[0] == chat_id), None)

    if current is None:
        await message.answer("Чат с таким ID не найден.")
        return

    new_status = not bool(current[4])
    await set_chat_active(chat_id, new_status)

    status = "🟢 Подписка включена" if new_status else "🔴 Подписка выключена"
    await message.answer(f"{status}: {current[1]}")



MAX_SUPPORT_LEN = 1500
MAX_REPLY_LEN = 3000


@dp.message(Command("support"))
async def support_cmd(message: Message):
    """Пользователь отправляет обращение в поддержку."""
    user = message.from_user
    if not user:
        return

    if await is_user_blocked(user.id):
        await message.answer("🚫 Ваш аккаунт заблокирован.")
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer(
            "Напишите обращение после команды:\n"
            "/support Текст вашего обращения\n\n"
            f"Максимум {MAX_SUPPORT_LEN} символов."
        )
        return

    text_body = parts[1].strip()
    if len(text_body) > MAX_SUPPORT_LEN:
        await message.answer(
            f"Слишком длинное сообщение. Сократите до {MAX_SUPPORT_LEN} символов."
        )
        return

    from bot.hardening import create_ticket
    ticket_id = await create_ticket(user.id, text_body)
    uname = f"@{user.username}" if user.username else "не указан"
    admin_text = (
        f"🆘 ОБРАЩЕНИЕ #{ticket_id}\n\n"
        f"👤 Имя: {user.first_name or '—'}\n"
        f"🔗 Username: {uname}\n"
        f"🆔 Telegram ID: {user.id}\n\n"
        f"💬 Сообщение:\n{text_body}\n\n"
        f"Ответить: /reply {ticket_id} ваш текст"
    )

    try:
        await bot.send_message(ADMIN_ID, admin_text)
        await message.answer(
            "✅ Ваше обращение отправлено в поддержку.\n"
            "Ожидайте ответа."
        )
    except Exception as e:
        logger.exception("Не удалось доставить обращение в поддержку: %s", e)
        await message.answer(
            "⚠️ Не удалось доставить обращение. Попробуйте позже."
        )


@dp.message(Command("reply"))
async def reply_cmd(message: Message):
    """Админ отвечает по номеру обращения: /reply TICKET_ID текст.
    Получатель берётся из самого обращения, поэтому ответ не уйдёт не тому пользователю."""
    if not is_admin(message):
        return
    from bot.hardening import get_ticket, add_admin_reply
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer("Формат: /reply TICKET_ID текст ответа")
        return
    try:
        ticket_id = int(parts[1].strip())
    except ValueError:
        await message.answer("TICKET_ID должен быть числом.")
        return
    reply_text = parts[2].strip()
    if not reply_text:
        await message.answer("Текст ответа не может быть пустым.")
        return
    if len(reply_text) > MAX_REPLY_LEN:
        await message.answer(f"Слишком длинный ответ. Максимум {MAX_REPLY_LEN} символов.")
        return
    ticket = await get_ticket(ticket_id)
    if not ticket:
        await message.answer(f"Обращение #{ticket_id} не найдено.")
        return
    try:
        await bot.send_message(ticket["telegram_id"],
                               f"💬 Ответ поддержки (обращение #{ticket_id}):\n\n{reply_text}")
        await add_admin_reply(ticket_id, reply_text, True)
        await message.answer(f"✅ Ответ по обращению #{ticket_id} отправлен пользователю {ticket['telegram_id']}")
    except Exception as e:
        logger.exception("Не удалось доставить ответ по обращению %s: %s", ticket_id, e)
        await add_admin_reply(ticket_id, reply_text, False)
        await message.answer(f"❌ Не доставлено (обращение #{ticket_id}). Причина: {type(e).__name__}")


@dp.message(Command("ticket"))
async def ticket_cmd(message: Message):
    if not is_admin(message):
        return
    from bot.hardening import get_ticket, ticket_history
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /ticket TICKET_ID")
        return
    t = await get_ticket(int(parts[1]))
    if not t:
        await message.answer("Обращение не найдено.")
        return
    hist = await ticket_history(t["id"])
    lines = [f"Обращение #{t['id']} · пользователь {t['telegram_id']} · {t['status']}"]
    for m in hist:
        who = "👤" if m["sender"] == "user" else ("🛠" if m["delivered"] else "⚠️ не доставлено")
        lines.append(f"{who} {m['body'][:300]}")
    await message.answer("\n".join(lines))


@dp.message(Command("closeticket"))
async def closeticket_cmd(message: Message):
    if not is_admin(message):
        return
    from bot.hardening import close_ticket
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /closeticket TICKET_ID")
        return
    ok = await close_ticket(int(parts[1]))
    await message.answer("✅ Обращение закрыто." if ok else "Обращение не найдено или уже закрыто.")


@dp.message(Command("user"))
async def user_card_cmd(message: Message):
    if not is_admin(message):
        return
    from bot.hardening import user_card
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
        await message.answer("Формат: /user TELEGRAM_ID")
        return
    await send_user_card(message, int(parts[1]))


async def send_user_card(message: Message, uid: int):
    from bot.hardening import user_card, activity_score
    from bot.database import compute_user_level
    c = await user_card(uid)
    if not c:
        await message.answer(f"Пользователь {uid} не найден.")
        return
    lvl = compute_user_level(await activity_score(uid))["level"]
    names = {"blocked": "заблокирован", "frozen": "заморожен", "active": "активирован", "not_activated": "не активирован"}
    text = (f"👤 {c['first_name'] or '—'} (@{c['username'] or '—'})\n"
            f"ID: {c['id']}\nРегистрация: {c['created_at']}\nСтатус: {names[c['status']]}\n"
            f"Баланс: {c['balance']} ⭐\nРефералов: {c['referrals']} (ожидают: {c['referrals_pending']})\n"
            f"Уровень: {lvl}\nЗаданий: {c['tasks_done']}\nЗаявок на вывод: {c['withdrawals']}\n"
            f"Пригласил: {c['referred_by'] or '—'}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚫 Блок", callback_data=f"uc:block:{uid}"),
         InlineKeyboardButton(text="✅ Разблок", callback_data=f"uc:unblock:{uid}")],
        [InlineKeyboardButton(text="❄️ Заморозить", callback_data=f"uc:freeze:{uid}"),
         InlineKeyboardButton(text="☀️ Разморозить", callback_data=f"uc:unfreeze:{uid}")],
        [InlineKeyboardButton(text="📜 История", callback_data=f"uc:hist:{uid}"),
         InlineKeyboardButton(text="👥 Рефералы", callback_data=f"uc:refs:{uid}")],
    ])
    await message.answer(text, reply_markup=kb)


@dp.callback_query(F.data.startswith("uc:"))
async def user_card_callback(query: CallbackQuery):
    if not query.from_user or not ADMIN_ID or query.from_user.id != ADMIN_ID:
        await query.answer("Нет доступа", show_alert=True)
        return
    from bot.hardening import user_history, user_referrals
    try:
        _, action, raw = query.data.split(":")
        uid = int(raw)
    except ValueError:
        await query.answer("Некорректные данные", show_alert=True)
        return
    if action in ("block", "freeze") and uid == ADMIN_ID:
        await query.answer("Нельзя применить к администратору", show_alert=True)
        return
    if action == "block":
        ok = await block_user(uid); note = "🚫 Заблокирован"
    elif action == "unblock":
        ok = await unblock_user(uid); note = "✅ Разблокирован"
    elif action == "freeze":
        ok = await set_user_frozen(uid, True, "Заморозка администратором"); note = "❄️ Заморожен"
    elif action == "unfreeze":
        ok = await set_user_frozen(uid, False); note = "☀️ Разморожен"
    elif action == "hist":
        h = await user_history(uid)
        await query.message.answer("📜 История:\n" + ("\n".join(
            f"#{x['id']} {x['amount']:+d} {x['operation']} — {x['description'][:60]}" for x in h) or "пусто"))
        await query.answer(); return
    elif action == "refs":
        r = await user_referrals(uid)
        await query.message.answer("👥 Рефералы:\n" + ("\n".join(
            f"{x['id']} @{x['username'] or '—'} {'активен' if x['activated'] else 'ожидает'}"
            f"{' (блок)' if x['blocked'] else ''}" for x in r) or "нет"))
        await query.answer(); return
    else:
        await query.answer("Неизвестное действие", show_alert=True); return
    await query.answer(note if ok else "Пользователь не найден", show_alert=not ok)


@dp.message(Command("setrefreward"))
async def setrefreward_cmd(message: Message):
    await referral_reward_cmd(message)


@dp.message(Command("blockuser"))
async def blockuser_cmd(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /blockuser TELEGRAM_ID")
        return

    try:
        target_id = int(parts[1].strip())
    except ValueError:
        await message.answer("TELEGRAM_ID должен быть числом.")
        return

    if target_id == ADMIN_ID:
        await message.answer("Нельзя заблокировать администратора.")
        return

    ok = await block_user(target_id)
    if not ok:
        await message.answer(f"Пользователь {target_id} не найден в базе.")
        return

    brief = await get_user_brief(target_id)
    uname = f"@{brief['username']}" if brief and brief.get("username") else "—"
    await message.answer(
        f"🚫 Пользователь заблокирован.\n"
        f"ID: {target_id}\n"
        f"Username: {uname}\n"
        f"Имя: {(brief or {}).get('first_name') or '—'}"
    )


@dp.message(Command("unblockuser"))
async def unblockuser_cmd(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /unblockuser TELEGRAM_ID")
        return

    try:
        target_id = int(parts[1].strip())
    except ValueError:
        await message.answer("TELEGRAM_ID должен быть числом.")
        return

    ok = await unblock_user(target_id)
    if not ok:
        await message.answer(f"Пользователь {target_id} не найден в базе.")
        return

    await message.answer(f"✅ Пользователь {target_id} разблокирован.")



@dp.message(Command("cancel"))
async def cancel_task_photo_submission(message: Message):
    uid = message.from_user.id if message.from_user else 0
    if await clear_pending_task_submission(uid):
        await message.answer("❎ Отправка фотографий отменена. Можешь начать заново в Mini App.")
    else:
        await message.answer("Сейчас нет активной отправки фотографий.")


@dp.message(F.photo)
async def receive_task_submission_photo(message: Message):
    user = message.from_user
    if not user:
        return
    if await is_user_blocked(user.id):
        await clear_pending_task_submission(user.id)
        await message.answer("🚫 Аккаунт заблокирован. Отправка задания остановлена.")
        return
    if await is_user_frozen(user.id):
        await clear_pending_task_submission(user.id)
        await message.answer("❄️ Аккаунт заморожен. Отправка заданий временно недоступна.")
        return
    session = await get_pending_task_submission(user.id)
    if not session:
        return
    photo = message.photo[-1]
    if photo.file_size and photo.file_size > 5 * 1024 * 1024:
        await message.answer("Фото больше 5 МБ. Отправь изображение меньшего размера.")
        return
    try:
        info = await bot.get_file(photo.file_id)
        stream = io.BytesIO()
        await bot.download_file(info.file_path, destination=stream)
        data = stream.getvalue()
        if len(data) > 5 * 1024 * 1024:
            await message.answer("Фото больше 5 МБ. Отправь изображение меньшего размера.")
            return
        progress = await add_pending_task_submission_photo(
            user.id, f"telegram_{len(session['images']) + 1}.jpg", data
        )
        if progress is None:
            await message.answer("Сессия отправки не найдена. Начни заново в Mini App.")
            return
        received, required = progress
        session = await get_pending_task_submission(user.id)
    except Exception:
        logger.exception("Photo download/save failed for %s", user.id)
        await message.answer("Не удалось сохранить фото. Отправь его ещё раз.")
        return
    if received < required:
        await message.answer(f"✅ Фото принято: {received}/{required}. Отправь следующее.")
        return
    sid = None
    try:
        sid = await create_submission(
            user.id,
            int(session["task_id"]),
            comment_text=session.get("comment"),
            screenshots=session["images"],
            allow_pending_photo_session=True,
        )
        if sid is None:
            await clear_pending_task_submission(user.id)
            await message.answer("Заявка не создана: возможно, у тебя уже есть заявка на проверке или исчерпан лимит.")
            return
        caption = (
            f"📸 MOROZWAY — заявка #{sid}\nЗадание: {session['task_title']} (#{session['task_id']})\n"
            f"Пользователь: {user.full_name}\nUsername: @{user.username or 'не указан'}\nTelegram ID: {user.id}"
        )
        images = session["images"]
        if len(images) == 1:
            filename, data = images[0]
            await bot.send_photo(ADMIN_ID, BufferedInputFile(data, filename=filename), caption=caption)
        else:
            for offset in range(0, len(images), 10):
                batch = images[offset:offset + 10]
                media = [InputMediaPhoto(
                    media=BufferedInputFile(data, filename=filename),
                    caption=caption if offset == 0 and index == 0 else None,
                ) for index, (filename, data) in enumerate(batch)]
                await bot.send_media_group(ADMIN_ID, media)
        await bot.send_message(
            ADMIN_ID,
            f"📥 Новая заявка #{sid}\nЗадание: {session['task_title']} (#{session['task_id']})\n"
            f"Награда: {session['task_reward']} ⭐\nФотографий: {len(images)}\n"
            f"Пользователь: {user.full_name}\nUsername: @{user.username or 'не указан'}\nTelegram ID: {user.id}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✅ Одобрить", callback_data=f"adm:approve:{sid}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"adm:reject:{sid}"),
            ]]),
        )
        await clear_pending_task_submission(user.id)
        await message.answer(f"✅ Все {required} фотографий получены. Заявка #{sid} отправлена на проверку.")
    except ValueError as exc:
        if sid is not None:
            await mark_submission_failed(sid)
        await clear_pending_task_submission(user.id)
        await message.answer(
            f"Не удалось создать заявку: {exc}\n"
            "Сессия очищена. Исправь доказательства и начни отправку заново в Mini App."
        )
    except Exception:
        if sid is not None:
            await mark_submission_failed(sid)
        logger.exception("Submission delivery failed for %s", user.id)
        await message.answer("Не удалось отправить заявку администратору. Попробуй позже.")



async def main():
    await init_db()
    from bot.extended_db import init_extra_db
    await init_extra_db()
    from bot.hardening import init_hardening
    await init_hardening()
    api_runner = await start_api(bot)
    print("Free Stars запущен!")
    try:
        set_polling_active(True)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        set_polling_active(False)
        await api_runner.cleanup()



@dp.message(Command("freezeuser"))
async def freezeuser_cmd(message: Message):
    if not is_admin(message):
        return

    raw_args = (message.text or "").split(maxsplit=2)
    if len(raw_args) < 2:
        await message.answer("Формат: /freezeuser TELEGRAM_ID [причина]")
        return

    try:
        target_id = int(raw_args[1].strip())
    except ValueError:
        await message.answer("TELEGRAM_ID должен быть числом.")
        return

    if target_id == ADMIN_ID:
        await message.answer("Нельзя заморозить администратора.")
        return

    reason = raw_args[2].strip() if len(raw_args) == 3 and raw_args[2].strip() else "Заморозка администратором"
    ok = await set_user_frozen(target_id, True, reason)
    if not ok:
        await message.answer(f"Пользователь {target_id} не найден в базе.")
        return

    brief = await get_user_brief(target_id)
    uname = f"@{brief['username']}" if brief and brief.get("username") else "—"
    await message.answer(
        f"❄️ Аккаунт заморожен (доступны только вход и просмотр).\n"
        f"ID: {target_id}\n"
        f"Username: {uname}\n"
        f"Причина: {reason}"
    )


@dp.message(Command("unfreezeuser"))
async def unfreezeuser_cmd(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /unfreezeuser TELEGRAM_ID")
        return

    try:
        target_id = int(parts[1].strip())
    except ValueError:
        await message.answer("TELEGRAM_ID должен быть числом.")
        return

    ok = await set_user_frozen(target_id, False)
    if not ok:
        await message.answer(f"Пользователь {target_id} не найден в базе.")
        return

    await message.answer(f"☀️ Заморозка снята для пользователя {target_id}.")


@dp.message(Command("refreward"))
async def referral_reward_cmd(message: Message):
    if not is_admin(message):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 1:
        current = await get_app_setting("referral_reward") or "2"
        try:
            current_value = max(0, min(1000, int(current)))
        except (ValueError, TypeError):
            current_value = 2
        await message.answer(f"Текущая награда за приглашённого друга: {current_value} ⭐")
        return

    try:
        value = int(parts[1].strip())
    except ValueError:
        await message.answer("Формат: /refreward [0–1000]")
        return
    if not 0 <= value <= 1000:
        await message.answer("Награда должна быть от 0 до 1000 Stars.")
        return

    await set_app_setting("referral_reward", str(value))
    await message.answer(
        f"✅ Награда за нового активированного друга установлена: {value} ⭐. "
        "Изменение действует на будущие активации."
    )



@dp.message(Command("preflight"))
async def preflight_cmd(message: Message):
    """Проверяет критичные настройки перед открытием Mini App пользователям."""
    if not is_admin(message):
        return

    checks = []
    checks.append(("ADMIN_ID", bool(ADMIN_ID), str(ADMIN_ID) if ADMIN_ID else "не задан"))
    checks.append((
        "Mini App URL",
        MINI_APP_URL.startswith("https://"),
        MINI_APP_URL,
    ))
    checks.append((
        "CORS",
        "https://moroz-code.github.io" in ALLOWED_ORIGINS,
        "GitHub Pages origin разрешён" if "https://moroz-code.github.io" in ALLOWED_ORIGINS
        else "добавь https://moroz-code.github.io в ALLOWED_ORIGINS",
    ))

    try:
        bot_info = await bot.get_me()
        checks.append(("Telegram Bot API", True, f"@{bot_info.username} · ID {bot_info.id}"))
    except Exception as exc:
        bot_info = None
        checks.append(("Telegram Bot API", False, type(exc).__name__))

    chats = await get_required_chats()
    if not chats:
        checks.append((
            "Обязательные подписки",
            False,
            "не настроены; добавь канал через /addchannel ID | Название | Ссылка | channel",
        ))
    elif bot_info:
        for chat_id, title, _link, _chat_type in chats:
            try:
                member = await bot.get_chat_member(chat_id, bot_info.id)
                status = chat_member_status_value(member)
                bot_is_admin = status in ("administrator", "creator")
                checks.append((
                    f"Канал: {title}",
                    bot_is_admin,
                    "бот администратор" if bot_is_admin else f"статус бота: {status}; нужны права администратора",
                ))
            except Exception as exc:
                checks.append((f"Канал: {title}", False, f"не удалось проверить: {type(exc).__name__}"))
    else:
        checks.append(("Обязательные подписки", False, "не удалось проверить права бота"))

    checks.append((
        "Получение обновлений",
        is_polling_active(),
        "polling запущен" if is_polling_active() else "polling не запущен",
    ))

    maintenance = await get_app_setting("maintenance") or "0"
    checks.append((
        "Режим техработ",
        maintenance != "1",
        "выключен" if maintenance != "1" else "ВКЛЮЧЁН — пользователи не смогут работать",
    ))

    try:
        port = int(os.getenv("API_PORT", "8080"))
        timeout = aiohttp.ClientTimeout(total=4)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"http://127.0.0.1:{port}/api/health") as response:
                payload = await response.json(content_type=None)
                ok = (
                    response.status == 200
                    and payload.get("ok") is True
                    and payload.get("ready") is True
                )
                checks.append((
                    "Локальный API",
                    ok,
                    f"HTTP {response.status} · {'готов к запуску' if ok else 'сервис работает, но предстартовые условия не выполнены'} · {payload}",
                ))
    except Exception as exc:
        checks.append(("Локальный API", False, type(exc).__name__))

    ready_before_summary = all(ok for _name, ok, _detail in checks)
    checks.append((
        "Готовность к запуску",
        ready_before_summary,
        "все критичные проверки пройдены" if ready_before_summary else "запуск заблокирован до исправления ошибок выше",
    ))
    passed = sum(1 for _name, ok, _detail in checks if ok)
    failed = len(checks) - passed
    lines = [
        f"🧪 Предстартовая проверка MOROZWAY: {passed}/{len(checks)}",
        "",
    ]
    for name, ok, detail in checks:
        lines.append(f"{'✅' if ok else '❌'} {name}: {detail}")
    lines.extend([
        "",
        "Это серверная проверка конфигурации. Первый вход, CAPTCHA, подписки, задание и заявка на вывод дополнительно проверяются реальным тестовым аккаунтом.",
    ])
    await message.answer("\n".join(lines))


@dp.message(Command("fraud"))
async def fraud_reports_cmd(message: Message):
    if not is_admin(message):
        return
    reports = await list_fraud_reports(limit=10)
    if not reports:
        await message.answer("🛡 Открытых подозрительных событий нет.")
        return
    lines = ["🛡 Последние подозрительные события:"]
    for item in reports:
        reporter = f"@{item['username']}" if item["username"] else item["first_name"]
        related = (
            f"\nСвязанный аккаунт: {item['related_user_id']} "
            f"(@{item['related_username'] or '—'})"
            if item["related_user_id"] is not None else ""
        )
        lines.append(
            f"\n#{item['id']} · {item['severity']} · {item['category']}"
            f"\nАккаунт: {item['telegram_id']} ({reporter})"
            f"{related}\nДетали: {item['details'][:500]}"
            f"\nДата: {item['created_at'][:19]}"
        )
    await message.answer("\n".join(lines))


@dp.message(Command("referrals"))
async def referrals_tree_cmd(message: Message):
    if not is_admin(message):
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Формат: /referrals TELEGRAM_ID")
        return
    try:
        root_id = int(parts[1].strip())
    except ValueError:
        await message.answer("TELEGRAM_ID должен быть числом.")
        return
    tree = await get_referral_tree(root_id, max_depth=3)
    if not tree:
        await message.answer("Пользователь не найден.")
        return
    lines = [f"🌳 Реферальное дерево пользователя {root_id} (до 3 уровней):"]
    for item in tree:
        indent = "  " * item["depth"]
        uname = f"@{item['username']}" if item["username"] else item["first_name"]
        status = "активирован" if item["is_activated"] else "не активирован"
        lines.append(
            f"{indent}• {item['telegram_id']} · {uname} · {status} · "
            f"{item['balance']} ★"
        )
    await message.answer("\n".join(lines))


if __name__ == "__main__":
    asyncio.run(main())
