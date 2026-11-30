import os
import aiohttp
from pathlib import Path
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
    InputMediaPhoto,
)

from bot.database import get_app_setting, set_app_setting
from bot.extended_db import (
    get_dashboard,
    get_pending_submissions,
    get_submission_details,
    review_submission,
    notify_submission_review,
)
from bot.database import review_withdrawal_request, get_pending_withdrawals
from bot.subscriptions import (
    get_all_required_chats,
    add_required_chat,
    remove_required_chat,
    set_chat_active,
)

admin_router = Router()

ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
pending_reject_custom = {}

REJECT_REASONS = {
    "blur": "Нечёткий или обрезанный скриншот",
    "unsub": "Нет подписки или не выполнено условие",
    "dup": "Повторный или некорректный отчёт",
}


def is_admin_id(uid: int) -> bool:
    return ADMIN_ID != 0 and uid == ADMIN_ID


def main_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📊 Статистика", callback_data="adm:stats"),
            InlineKeyboardButton(text="⚙️ Система", callback_data="adm:sys"),
        ],
        [
            InlineKeyboardButton(text="📢 Каналы", callback_data="adm:chans"),
            InlineKeyboardButton(text="📥 Заявки", callback_data="adm:subs"),
        ],
        [
            InlineKeyboardButton(text="💸 Выводы", callback_data="adm:withdrawals"),
            InlineKeyboardButton(text="🔄 Обновить", callback_data="adm:home"),
        ],
    ])


def reject_reasons_kb(sid: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🖼 Нечёткий скриншот", callback_data=f"adm:rej_r:{sid}:blur")],
        [InlineKeyboardButton(text="⚠️ Не выполнено условие", callback_data=f"adm:rej_r:{sid}:unsub")],
        [InlineKeyboardButton(text="♻️ Повтор/ошибка", callback_data=f"adm:rej_r:{sid}:dup")],
        [InlineKeyboardButton(text="✍️ Своя причина", callback_data=f"adm:rej_c:{sid}")],
        [
            InlineKeyboardButton(text="❌ Отклонить без причины", callback_data=f"adm:rej_r:{sid}:none"),
            InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:subs"),
        ],
    ])


async def get_live_system_status(bot):
    """Return live API, Telegram and polling status for the admin screen."""
    port = int(os.getenv("API_PORT", "8080"))
    payload = {}
    try:
        timeout = aiohttp.ClientTimeout(total=3)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"http://127.0.0.1:{port}/api/health") as response:
                payload = await response.json(content_type=None)
                api_ok = response.status == 200 and payload.get("ok") is True
                api_ready = api_ok and payload.get("launch_ready") is True
                if api_ready:
                    api_status = f"готов к запуску · HTTP {response.status}"
                elif api_ok:
                    blockers = []
                    if not payload.get("required_chats_configured"):
                        blockers.append("не настроены обязательные каналы")
                    elif not payload.get("required_chats_ok"):
                        blockers.append("боту нужны права администратора в каналах")
                    if not payload.get("polling_active"):
                        blockers.append("polling не активен")
                    if not payload.get("admin_configured"):
                        blockers.append("не задан ADMIN_ID")
                    if not payload.get("maintenance_off"):
                        blockers.append("включены техработы")
                    api_status = "работает, но не готов · " + (", ".join(blockers) or "проверь конфигурацию")
                else:
                    api_status = f"ошибка · HTTP {response.status}"
    except Exception as exc:
        api_status = f"нет связи · {type(exc).__name__}"

    try:
        await bot.get_me()
        telegram_status = "подключён" if payload.get("telegram_api_ok") is not False else "ошибка проверки Telegram"
    except Exception as exc:
        telegram_status = f"ошибка · {type(exc).__name__}"

    if payload.get("polling_active") is True and payload.get("polling_ready") is True:
        polling_status = "активен"
    elif payload.get("polling_ready") is False:
        polling_status = "не готов · webhook или проверка недоступна"
    else:
        polling_status = "не активен или не проверен"

    count = int(payload.get("required_chat_count") or 0)
    if not payload.get("required_chats_configured"):
        channels_status = "не настроены"
    elif payload.get("required_chats_ok"):
        channels_status = f"проверены · {count}"
    else:
        channels_status = f"нет прав администратора · {count}"

    launch_status = "ГОТОВ" if payload.get("launch_ready") is True else "НЕ ГОТОВ"
    return api_status, telegram_status, polling_status, channels_status, launch_status


async def render_home_text():
    d = await get_dashboard()
    maint = await get_app_setting("maintenance") or "0"
    m_status = "🔴 ВКЛ (техработы)" if maint == "1" else "🟢 ВЫКЛ (работает)"
    return (
        "🛠 <b>MOROZWAY ADMIN</b>\n\n"
        f"👥 Пользователей: <b>{d['users']}</b> (активных: <b>{d['active']}</b>)\n"
        f"⭐ Сумма балансов: <b>{d['balance']}</b>\n"
        f"📥 Заявок на проверке: <b>{d['pending']}</b>\n"
        f"🛡 Режим: {m_status}"
    )


@admin_router.message(Command("admin"))
async def cmd_admin(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        return
    await message.answer(
        await render_home_text(),
        reply_markup=main_menu_kb(),
        parse_mode="HTML",
    )


@admin_router.message(Command("maintenance"))
async def cmd_maint(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        return
    args = (message.text or "").split(maxsplit=1)
    if len(args) == 2 and args[1].strip() in ("on", "off", "1", "0"):
        val = "1" if args[1].strip() in ("on", "1") else "0"
        await set_app_setting("maintenance", val)
    cur = await get_app_setting("maintenance") or "0"
    await message.answer(
        f"Режим техработ: {'🔴 ВКЛ' if cur == '1' else '🟢 ВЫКЛ'}"
    )


@admin_router.callback_query(F.data == "adm:home")
async def cb_home(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        await query.message.edit_text(
            await render_home_text(),
            reply_markup=main_menu_kb(),
            parse_mode="HTML",
        )
    except Exception:
        pass
    await query.answer()


@admin_router.callback_query(F.data == "adm:stats")
async def cb_stats(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    d = await get_dashboard()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:home")]
    ])
    text = (
        "📊 <b>Подробная статистика</b>\n\n"
        f"• Всего пользователей: <b>{d['users']}</b>\n"
        f"• Активированных: <b>{d['active']}</b>\n"
        f"• Ожидают проверки: <b>{d['pending']}</b>\n"
        f"• Суммарный баланс: <b>{d['balance']}</b> ⭐"
    )
    try:
        await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass
    await query.answer()


@admin_router.callback_query(F.data == "adm:sys")
async def cb_sys(query: CallbackQuery, *, answer: bool = True):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    maint = await get_app_setting("maintenance") or "0"
    api_status, telegram_status, polling_status, channels_status, launch_status = await get_live_system_status(query.bot)
    toggle_text = "🟢 Выключить техработы" if maint == "1" else "🔴 Включить техработы"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=toggle_text, callback_data="adm:toggle_maint")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:home")],
    ])
    text = (
        "⚙️ <b>Состояние системы</b>\n\n"
        f"• Техработы: <b>{'ВКЛ' if maint == '1' else 'ВЫКЛ'}</b>\n"
        f"• API Mini App: <b>{api_status}</b>\n"
        f"• Telegram Bot API: <b>{telegram_status}</b>\n"
        f"• Получение обновлений: <b>{polling_status}</b>\n"
        f"• Обязательные каналы: <b>{channels_status}</b>\n"
        f"• Готовность к запуску: <b>{launch_status}</b>"
    )
    try:
        await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass
    if answer:
        await query.answer()


@admin_router.callback_query(F.data == "adm:toggle_maint")
async def cb_toggle_maint(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    cur = await get_app_setting("maintenance") or "0"
    new_val = "0" if cur == "1" else "1"
    await set_app_setting("maintenance", new_val)
    await query.answer(f"Техработы: {'ВКЛ' if new_val == '1' else 'ВЫКЛ'}")
    await cb_sys(query, answer=False)


@admin_router.callback_query(F.data == "adm:chans")
async def cb_chans(query: CallbackQuery, *, answer: bool = True):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    chats = await get_all_required_chats()
    lines = ["📢 <b>Обязательные каналы</b>\n"]
    rows = []
    if not chats:
        lines.append("Список пуст.")
    else:
        for chat_id, title, _link, _ctype, is_active in chats[:15]:
            icon = "🟢" if is_active else "🔴"
            lines.append(f"{icon} <b>{title}</b> (<code>{chat_id}</code>)")
            rows.append([
                InlineKeyboardButton(
                    text=f"{icon} {title[:18]}",
                    callback_data=f"adm:ctog:{chat_id}",
                ),
                InlineKeyboardButton(
                    text="🗑",
                    callback_data=f"adm:cdel:{chat_id}",
                ),
            ])
    lines.append(
        "\nДобавить: <code>/addchannel ID | Название | Ссылка | channel/group</code>"
    )
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:home")])
    try:
        await query.message.edit_text(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    except Exception:
        pass
    if answer:
        await query.answer()


@admin_router.callback_query(F.data.startswith("adm:ctog:"))
async def cb_ctog(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        chat_id = int(query.data.split(":")[2])
    except (IndexError, ValueError):
        await query.answer("Ошибка ID", show_alert=True)
        return
    chats = await get_all_required_chats()
    cur = next((c for c in chats if c[0] == chat_id), None)
    answered = False
    if cur:
        await set_chat_active(chat_id, not bool(cur[4]))
        await query.answer("Статус изменён")
        answered = True
    await cb_chans(query, answer=not answered)


@admin_router.callback_query(F.data.startswith("adm:cdel:"))
async def cb_cdel(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        chat_id = int(query.data.split(":")[2])
    except (IndexError, ValueError):
        await query.answer("Ошибка ID", show_alert=True)
        return
    await remove_required_chat(chat_id)
    await query.answer("Канал удалён")
    await cb_chans(query, answer=False)


@admin_router.callback_query(F.data == "adm:subs")
async def cb_subs(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    subs = await get_pending_submissions(limit=10)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:home")]
    ])
    if not subs:
        try:
            await query.message.edit_text(
                "📥 <b>Заявки на проверке</b>\n\nНет новых заявок.",
                reply_markup=kb,
                parse_mode="HTML",
            )
        except Exception:
            pass
        await query.answer()
        return

    await query.answer()
    for sid, uid, created in subs[:5]:
        details = await get_submission_details(sid) or {}
        task_label = details.get("task_title") or f"#{details.get('task_id') or '—'}"
        reward = details.get("task_reward") if details.get("task_reward") is not None else "—"
        shots = details.get("screenshots_count", 0)
        comment = details.get("comment_text")
        comment_line = f"\n💬 Комментарий: {comment}" if comment else ""
        text = (
            f"📥 <b>Заявка #{sid}</b>\n"
            f"Задание: <b>{task_label}</b> (награда: <b>{reward}</b> ⭐)\n"
            f"Скриншотов: <b>{shots}</b>\n"
            f"Пользователь: <code>{uid}</code>{comment_line}\n"
            f"Дата: {created[:19]}"
        )
        action_row = [
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"adm:approve:{sid}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"adm:reject:{sid}"),
        ]
        if shots:
            action_row.append(
                InlineKeyboardButton(text=f"🖼 Файлы ({shots})", callback_data=f"adm:files:{sid}")
            )
        row_kb = InlineKeyboardMarkup(inline_keyboard=[action_row])
        await query.message.answer(text, reply_markup=row_kb, parse_mode="HTML")


@admin_router.callback_query(F.data.startswith("adm:files:"))
async def cb_sub_files(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        sid = int(query.data.split(":")[2])
    except (IndexError, ValueError):
        await query.answer("Ошибка ID", show_alert=True)
        return

    details = await get_submission_details(sid)
    if not details or not details.get("files"):
        await query.answer("Файлы не найдены", show_alert=True)
        return

    existing_files = [
        f for f in details["files"]
        if f.get("file_path") and Path(f["file_path"]).is_file()
    ]
    if not existing_files:
        await query.answer("Файлы на диске отсутствуют", show_alert=True)
        return

    await query.answer("Отправляю скриншоты...")
    if len(existing_files) == 1:
        await query.message.answer_photo(
            FSInputFile(existing_files[0]["file_path"]),
            caption=f"🖼 Заявка #{sid} — файл 1/1",
        )
    else:
        for offset in range(0, len(existing_files), 10):
            batch = existing_files[offset:offset + 10]
            media = [
                InputMediaPhoto(
                    media=FSInputFile(item["file_path"]),
                    caption=f"🖼 Заявка #{sid} (часть {offset // 10 + 1})" if idx == 0 else None,
                )
                for idx, item in enumerate(batch)
            ]
            await query.message.answer_media_group(media=media)


async def _finalize_review(bot, target_message, admin_id: int, sid: int, approve: bool, reason: str | None = None):
    res = await review_submission(sid, admin_id, approve, rejection_reason=reason)
    if res == "not_found":
        return "Заявка не найдена", False
    if res == "already_reviewed":
        return "Заявка уже проверена", False

    notified = False
    try:
        notified = await notify_submission_review(bot, sid)
    except Exception:
        notified = False

    notify_note = " (уведомление отправлено)" if notified else " (уведомление не отправлено)"
    if approve:
        return f"✅ Одобрено #{sid}{notify_note}", True

    reason_note = f"\nПричина: {reason}" if reason else ""
    return f"❌ Отклонено #{sid}{reason_note}{notify_note}", True


@admin_router.callback_query(F.data.startswith("adm:approve:"))
async def cb_approve(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        sid = int(query.data.split(":")[2])
    except (IndexError, ValueError):
        await query.answer("Ошибка ID", show_alert=True)
        return

    msg, ok = await _finalize_review(
        query.bot, query.message, query.from_user.id, sid, approve=True
    )
    await query.answer(msg, show_alert=not ok)
    if ok:
        try:
            await query.message.edit_text(f"✅ Заявка #{sid} одобрена и начислена.")
        except Exception:
            pass


@admin_router.callback_query(F.data.startswith("adm:reject:"))
async def cb_reject(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        sid = int(query.data.split(":")[2])
    except (IndexError, ValueError):
        await query.answer("Ошибка ID", show_alert=True)
        return

    details = await get_submission_details(sid)
    if not details:
        await query.answer("Заявка не найдена", show_alert=True)
        return
    if details["status"] != "pending":
        await query.answer("Заявка уже проверена", show_alert=True)
        return

    try:
        await query.message.edit_text(
            f"❌ <b>Отклонение заявки #{sid}</b>\n\nВыберите причину отклонения или введите свою:",
            reply_markup=reject_reasons_kb(sid),
            parse_mode="HTML",
        )
    except Exception:
        pass
    await query.answer()


@admin_router.callback_query(F.data.startswith("adm:rej_r:"))
async def cb_reject_reason(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    parts = query.data.split(":")
    if len(parts) < 4:
        await query.answer("Ошибка данных", show_alert=True)
        return
    try:
        sid = int(parts[2])
    except ValueError:
        await query.answer("Ошибка ID", show_alert=True)
        return

    code = parts[3]
    reason = None if code == "none" else REJECT_REASONS.get(code)
    msg, ok = await _finalize_review(
        query.bot, query.message, query.from_user.id, sid, approve=False, reason=reason
    )
    await query.answer(msg[:190], show_alert=not ok)
    if ok:
        try:
            await query.message.edit_text(msg)
        except Exception:
            pass


@admin_router.callback_query(F.data.startswith("adm:rej_c:"))
async def cb_reject_custom_prompt(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return
    try:
        sid = int(query.data.split(":")[2])
    except (IndexError, ValueError):
        await query.answer("Ошибка ID", show_alert=True)
        return

    pending_reject_custom[query.from_user.id] = sid
    await query.answer()
    await query.message.answer(
        f"✍️ Напишите причину отклонения заявки #{sid} одним сообщением:"
    )


@admin_router.message(
    F.text & ~F.text.startswith("/"),
    lambda message: bool(message.from_user and message.from_user.id in pending_reject_custom),
)
async def handle_custom_reject_reason(message: Message):
    if not message.from_user or not is_admin_id(message.from_user.id):
        return
    sid = pending_reject_custom.pop(message.from_user.id, None)
    if sid is None:
        return

    reason = (message.text or "").strip()[:500] or None
    msg, ok = await _finalize_review(
        message.bot, message, message.from_user.id, sid, approve=False, reason=reason
    )
    await message.answer(msg)



@admin_router.callback_query(F.data.startswith("wd:"))
async def cb_withdrawal_review(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return

    parts = (query.data or "").split(":")
    if len(parts) != 3 or parts[1] not in ("paid", "reject") or not parts[2].isdigit():
        await query.answer("Некорректная заявка", show_alert=True)
        return

    withdrawal_id = int(parts[2])
    action = parts[1]
    result = await review_withdrawal_request(
        withdrawal_id,
        query.from_user.id,
        action,
    )
    if not result.get("ok"):
        error = result.get("error")
        message = "Заявка не найдена" if error == "not_found" else "Заявка уже обработана"
        await query.answer(message, show_alert=True)
        return

    user_id = int(result["telegram_id"])
    amount = int(result["amount"])
    if action == "paid":
        admin_text = f"✅ Заявка на вывод #{withdrawal_id} отмечена выплаченной."
        user_text = f"✅ Заявка на вывод #{withdrawal_id} на {amount} Stars отмечена владельцем как выплаченная."
    else:
        admin_text = f"❌ Заявка на вывод #{withdrawal_id} отклонена. {amount} Stars возвращены на баланс."
        user_text = f"❌ Заявка на вывод #{withdrawal_id} отклонена. {amount} Stars возвращены на ваш баланс."

    await query.answer("Статус сохранён")
    try:
        await query.message.edit_text(admin_text)
    except Exception:
        pass
    try:
        await query.bot.send_message(user_id, user_text)
    except Exception:
        pass



@admin_router.callback_query(F.data == "adm:withdrawals")
async def cb_withdrawals(query: CallbackQuery):
    if not query.from_user or not is_admin_id(query.from_user.id):
        await query.answer("Нет доступа", show_alert=True)
        return

    items = await get_pending_withdrawals(limit=10)
    if not items:
        text = "💸 Заявки на вывод\n\nНет заявок, ожидающих обработки."
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:home")]
        ])
    else:
        lines = ["💸 Заявки на вывод (ожидают обработки):"]
        rows = []
        for item in items:
            lines.append(
                f"\n#{item['id']} · {item['amount']} Stars\n"
                f"Telegram ID: {item['telegram_id']}\n"
                f"Получатель: {item['destination']}\n"
                f"Способ: {item['method']}\n"
                f"Дата: {str(item['created_at'])[:19]}"
            )
            rows.append([
                InlineKeyboardButton(
                    text=f"✅ Выплачено #{item['id']}",
                    callback_data=f"wd:paid:{item['id']}",
                ),
                InlineKeyboardButton(
                    text=f"❌ Отклонить #{item['id']}",
                    callback_data=f"wd:reject:{item['id']}",
                ),
            ])
        rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:home")])
        text = "\n".join(lines)
        keyboard = InlineKeyboardMarkup(inline_keyboard=rows)

    try:
        await query.message.edit_text(text, reply_markup=keyboard)
    except Exception:
        await query.message.answer(text, reply_markup=keyboard)
    await query.answer()
