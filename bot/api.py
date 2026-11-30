import os
import json
import hmac
import hashlib
import time
import logging
import re
from urllib.parse import parse_qsl

from aiohttp import web

from bot.runtime import is_polling_active
from aiogram.types import (
    InputMediaPhoto,
    BufferedInputFile,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

from bot.database import (
    get_user_stats,
    get_app_setting,
    is_user_blocked,
    is_user_frozen,
    get_user_freeze_info,
    create_captcha_challenge,
    verify_captcha_challenge,
    create_withdrawal_request,
    list_user_withdrawals,
    compute_user_level,
    get_leaderboard,
    get_referral_leaderboard,
)
from bot.extended_db import (
    get_tasks_for_user,
    complete_direct_task,
    init_extra_db,
    get_user_active,
    create_submission,
    mark_submission_failed,
    create_pending_task_submission,
    get_pending_task_submission,
    clear_pending_task_submission,
    get_tasks,
    get_task,
    has_pending_submission,
)
from bot.hardening import rate_limit_middleware, activity_score
from bot.subscriptions import check_user_subscriptions, get_required_chats, chat_member_status_value, is_chat_member

logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
ALLOWED_ORIGINS = {
    x.strip()
    for x in os.getenv("ALLOWED_ORIGINS", "https://moroz-code.github.io").split(",")
    if x.strip()
}


def verify_init_data(init_data):
    if not init_data or not BOT_TOKEN:
        return None
    try:
        values = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = values.pop("hash", "")
        if not received_hash:
            return None
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received_hash):
            return None
        auth_date = int(values.get("auth_date", "0"))
        now = int(time.time())
        if auth_date > now + 60 or now - auth_date > 86400:
            return None
        user = json.loads(values.get("user", "{}"))
        user_id = int(user.get("id", 0))
        if not user_id:
            return None
        return user
    except Exception:
        return None


@web.middleware
async def cors_middleware(request, handler):
    if request.method == "OPTIONS":
        response = web.Response(status=204)
    else:
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            response = exc
    origin = request.headers.get("Origin", "")
    if origin in ALLOWED_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Telegram-Init-Data"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


async def authenticated_user(request):
    raw = request.headers.get("X-Telegram-Init-Data", "")
    user = verify_init_data(raw)
    if not user:
        raise web.HTTPUnauthorized(text="Telegram authorization failed")
    user_id = int(user["id"])

    if await is_user_blocked(user_id):
        raise web.HTTPForbidden(text="User is blocked")
    if not await get_user_active(user_id):
        raise web.HTTPForbidden(text="User is not activated")
    if not await get_required_chats():
        raise web.HTTPServiceUnavailable(text="Required subscriptions are not configured")
    missing = await check_user_subscriptions(request.app["bot"], user_id)
    if missing:
        raise web.HTTPForbidden(text="Required subscriptions are missing")
    if (await get_app_setting("maintenance") or "0") == "1":
        raise web.HTTPServiceUnavailable(text="Maintenance mode")
    return user


async def health(request):
    # Liveness stays HTTP 200; launch readiness also requires a live polling loop.
    payload = await startup_preflight(request.app["bot"])
    payload["polling_active"] = is_polling_active()
    payload["required_chats_configured"] = bool(payload.get("required_chat_count"))
    payload["launch_ready"] = all((
        payload.get("telegram_api_ok") is True,
        payload.get("polling_ready") is True,
        payload.get("polling_active") is True,
        payload.get("required_chats_configured") is True,
        payload.get("required_chats_ok") is True,
        payload.get("admin_configured") is True,
        payload.get("maintenance_off") is True,
    ))
    payload["ready"] = payload["launch_ready"]
    request.app["startup_preflight"] = payload
    return web.json_response({
        "ok": True,
        "service": "morozway-api",
        **payload,
    })


async def startup_preflight(bot) -> dict:
    """Безопасная сводка доступности Telegram и обязательных каналов для health-check."""
    result = {
        "telegram_api_ok": False,
        "polling_ready": False,
        "required_chats_ok": False,
        "required_chats_configured": False,
        "required_chat_count": 0,
        "admin_configured": bool(ADMIN_ID),
        "maintenance_off": False,
        "ready": False,
    }
    try:
        bot_info = await bot.get_me()
        result["telegram_api_ok"] = True
    except Exception:
        logger.exception("Telegram startup preflight: get_me failed")
        return result

    try:
        webhook = await bot.get_webhook_info()
        result["polling_ready"] = not bool(webhook.url)
    except Exception:
        logger.exception("Telegram startup preflight: get_webhook_info failed")

    try:
        chats = await get_required_chats()
        result["required_chat_count"] = len(chats)
        result["required_chats_configured"] = bool(chats)
        # An empty list previously passed because all([]) is true. The
        # product requires at least one owner-selected subscription channel.
        all_admin = bool(chats)
        for chat_id, _title, _link, _chat_type in chats:
            try:
                member = await bot.get_chat_member(chat_id, bot_info.id)
                status = chat_member_status_value(member)
                if status not in ("administrator", "creator"):
                    all_admin = False
            except Exception:
                logger.exception(
                    "Telegram startup preflight: required chat permission check failed"
                )
                all_admin = False
        result["required_chats_ok"] = all_admin
    except Exception:
        logger.exception("Telegram startup preflight: required chats could not be loaded")

    try:
        result["maintenance_off"] = (await get_app_setting("maintenance") or "0") != "1"
    except Exception:
        logger.exception("Telegram startup preflight: maintenance setting unavailable")

    result["ready"] = all(
        result[key]
        for key in (
            "telegram_api_ok",
            "polling_ready",
            "required_chats_ok",
            "admin_configured",
            "maintenance_off",
        )
    )
    return result


async def me(request):
    user = await authenticated_user(request)
    stats = await get_user_stats(int(user["id"]))
    if not stats:
        raise web.HTTPNotFound(text="User not found")

    bot = request.app["bot"]
    bot_info = await bot.get_me()
    task_list = await get_tasks_for_user(int(user["id"]), active_only=True)
    if bot_info.username:
        for task_item in task_list:
            if task_item.get("task_type") == "open_bot":
                task_item["target_url"] = f"https://t.me/{bot_info.username}?start=task_{task_item['id']}"

    reward = await get_app_setting("comment_reward") or "2"
    required = await get_app_setting("comment_screenshots_required") or "10"
    try:
        reward = max(0, min(1000, int(reward)))
        required = max(1, min(20, int(required)))
    except (ValueError, TypeError):
        reward, required = 2, 10

    referral_reward_raw = await get_app_setting("referral_reward") or "2"
    try:
        referral_reward = max(0, min(1000, int(referral_reward_raw)))
    except (ValueError, TypeError):
        referral_reward = 2

    return web.json_response({
        "user": {
            "id": int(user["id"]),
            "first_name": user.get("first_name", ""),
            "username": user.get("username", ""),
            "photo_url": user.get("photo_url", ""),
        },
        "stats": stats,
            "level": compute_user_level(await activity_score(int(user["id"]))),
        "referral_link": f"https://t.me/{bot_info.username}?start=ref_{stats['referral_code']}",
        "referral_reward": referral_reward,
        "tasks": task_list,
        "task": {
            "reward": reward,
            "required_screenshots": required,
            "description": await get_app_setting("task_description") or "Выполни задание и отправь доказательства на проверку.",
            "comment": await get_app_setting("task_comment") or "Текст задания пока не задан.",
        },
    })


async def submit(request):
    user = await authenticated_user(request)
    user_id = int(user["id"])
    if await is_user_frozen(user_id):
        freeze_info = await get_user_freeze_info(user_id)
        return web.json_response(
            {
                "ok": False,
                "error": "account_frozen",
                "reason": freeze_info.get("reason"),
            },
            status=403,
        )
    bot = request.app["bot"]

    reader = await request.multipart()
    images = []
    total = 0
    task_id = None
    comment_text = None

    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name == "task_id":
            raw_task_id = (await part.text()).strip()
            if not raw_task_id.isdigit():
                raise web.HTTPBadRequest(text="Invalid task ID")
            task_id = int(raw_task_id)
            continue
        if part.name == "comment":
            comment_text = ((await part.text()) or "").strip()[:1500] or None
            continue
        if part.name != "screenshots":
            continue

        data = await part.read(decode=False)
        total += len(data)
        if len(data) > 5 * 1024 * 1024 or total > 45 * 1024 * 1024:
            raise web.HTTPRequestEntityTooLarge(
                max_size=45 * 1024 * 1024,
                actual_size=total,
            )

        valid = (
            data.startswith(b"\xff\xd8\xff")
            or data.startswith(b"\x89PNG\r\n\x1a\n")
            or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")
        )
        if not valid:
            raise web.HTTPBadRequest(
                text="Only JPEG, PNG and WEBP images are accepted"
            )

        images.append((part.filename or f"proof_{len(images) + 1}.jpg", data))
        if len(images) > 20:
            raise web.HTTPBadRequest(text="Maximum 20 images")

    if task_id is None:
        raise web.HTTPBadRequest(text="Task ID is required")

    task = await get_task(task_id)
    if not task or not task[6]:
        raise web.HTTPBadRequest(text="Task not found or inactive")
    if str(task[7] or "proof") != "proof":
        raise web.HTTPBadRequest(text="This task does not use screenshot submission")

    task_title = task[1]
    task_reward = int(task[4])
    required = int(task[5])

    if len(images) != required:
        raise web.HTTPBadRequest(
            text=f"Exactly {required} screenshots are required"
        )

    if not ADMIN_ID:
        raise web.HTTPServiceUnavailable(text="ADMIN_ID is not configured")

    try:
        sid = await create_submission(
            user_id,
            task_id,
            comment_text=comment_text,
            screenshots=images,
        )
    except ValueError as exc:
        raise web.HTTPConflict(text=str(exc))
    if sid is None:
        raise web.HTTPConflict(text="You already have a pending submission")

    comment_line = f"\nКомментарий: {comment_text}" if comment_text else ""
    caption = (
        f"📸 MOROZWAY — заявка #{sid}\n"
        f"Задание: {task_title} (#{task_id})\n"
        f"Пользователь: {user.get('first_name', '')}\n"
        f"Telegram ID: {user_id}{comment_line}"
    )

    try:
        if len(images) == 1:
            filename, data = images[0]
            await bot.send_photo(
                chat_id=ADMIN_ID,
                photo=BufferedInputFile(data, filename=filename),
                caption=caption,
            )
        else:
            for offset in range(0, len(images), 10):
                batch = images[offset:offset + 10]
                media = []
                for index, (filename, data) in enumerate(batch):
                    media.append(
                        InputMediaPhoto(
                            media=BufferedInputFile(data, filename=filename),
                            caption=caption if offset == 0 and index == 0 else None,
                        )
                    )
                await bot.send_media_group(chat_id=ADMIN_ID, media=media)

        await bot.send_message(
            ADMIN_ID,
            f"📥 Новая заявка #{sid}\n"
            f"Задание: {task_title} (#{task_id})\n"
            f"Награда: {task_reward} ⭐\n"
            f"Скриншотов: {len(images)}\n"
            f"Пользователь: {user.get('first_name', '')}\n"
            f"Username: @{user.get('username') or 'не указан'}\n"
            f"Telegram ID: {user_id}{comment_line}",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[
                    InlineKeyboardButton(
                        text="✅ Одобрить",
                        callback_data=f"adm:approve:{sid}",
                    ),
                    InlineKeyboardButton(
                        text="❌ Отклонить",
                        callback_data=f"adm:reject:{sid}",
                    ),
                ]]
            ),
        )
    except Exception:
        await mark_submission_failed(sid)
        raise web.HTTPBadGateway(
            text="Could not deliver screenshots to administrator"
        )

    return web.json_response({
        "ok": True,
        "submission_id": sid,
        "task_id": task_id,
        "screenshots_saved": len(images),
    })


async def submit_start(request):
    user = await authenticated_user(request)
    user_id = int(user["id"])
    if await is_user_frozen(user_id):
        raise web.HTTPForbidden(text="Account is frozen")
    if not ADMIN_ID:
        raise web.HTTPServiceUnavailable(text="ADMIN_ID is not configured")
    bot = request.app["bot"]
    try:
        payload = await request.json()
        task_id = int(payload.get("task_id", 0))
    except (ValueError, TypeError):
        raise web.HTTPBadRequest(text="Invalid task ID")
    task = await get_task(task_id)
    if not task or not task[6]:
        raise web.HTTPBadRequest(text="Task not found or inactive")
    if str(task[7] or "proof") != "proof":
        raise web.HTTPBadRequest(text="This task does not use screenshot submission")
    user_tasks = await get_tasks_for_user(user_id, active_only=True)
    task_state = next((item for item in user_tasks if int(item["id"]) == task_id), None)
    if not task_state:
        raise web.HTTPNotFound(text="Task not found")
    if task_state["user_status"] not in ("available", "rejected"):
        raise web.HTTPConflict(text="Это задание сейчас недоступно. Обнови список заданий.")
    if await has_pending_submission(user_id):
        raise web.HTTPConflict(
            text="У тебя уже есть заявка на проверке. Дождись решения администратора."
        )
    required = max(1, min(20, int(task[5])))
    created = await create_pending_task_submission(
        user_id, task_id, str(task[1]), int(task[4]), required,
        str(payload.get("comment", ""))[:1500],
    )
    if not created:
        raise web.HTTPConflict(
            text="Задание недоступно: уже есть активная отправка или лимит выполнений исчерпан."
        )
    try:
        await bot.send_message(
            user_id,
            f"📸 Заявка на задание «{task[1]}» создана.\n"
            f"Отправь сюда {required} фотографий отдельными сообщениями.\n"
            "После получения всех фото я передам заявку администратору.\n"
            "Для отмены отправь /cancel."
        )
    except Exception:
        await clear_pending_task_submission(user_id)
        raise web.HTTPBadGateway(text="Could not message user in Telegram")
    return web.json_response({"ok": True, "required": required})


async def _auth_basic_user(request):
    raw = request.headers.get("X-Telegram-Init-Data", "")
    user = verify_init_data(raw)
    if not user:
        raise web.HTTPUnauthorized(text="Telegram authorization failed")
    user_id = int(user["id"])
    if await is_user_blocked(user_id):
        raise web.HTTPForbidden(text="User is blocked")
    if await is_user_frozen(user_id):
        raise web.HTTPForbidden(text="Account is frozen")
    if (await get_app_setting("maintenance") or "0") == "1":
        raise web.HTTPServiceUnavailable(text="Maintenance mode")
    return user


async def captcha_new(request):
    user = await _auth_basic_user(request)
    user_id = int(user["id"])
    bot = request.app["bot"]
    if not await get_required_chats():
        return web.json_response(
            {
                "ok": False,
                "error": "required_subscriptions_not_configured",
                "message": "Владелец ещё не настроил обязательные каналы.",
            },
            status=503,
        )
    missing = await check_user_subscriptions(bot, user_id)
    if missing:
        return web.json_response(
            {
                "ok": False,
                "error": "subscriptions_missing",
                "missing": [{"title": t, "invite_link": l} for t, l in missing],
            },
            status=403,
        )
    if await get_user_active(user_id):
        return web.json_response({"ok": True, "already_activated": True})
    challenge = await create_captcha_challenge(user_id)
    return web.json_response({"ok": True, "already_activated": False, "challenge": challenge})


async def captcha_verify(request):
    user = await _auth_basic_user(request)
    user_id = int(user["id"])
    if not await get_required_chats():
        return web.json_response(
            {
                "ok": False,
                "error": "required_subscriptions_not_configured",
                "message": "Владелец ещё не настроил обязательные каналы.",
            },
            status=503,
        )
    missing = await check_user_subscriptions(request.app["bot"], user_id)
    if missing:
        return web.json_response(
            {
                "ok": False,
                "error": "subscriptions_missing",
                "missing": [{"title": t, "invite_link": l} for t, l in missing],
            },
            status=403,
        )
    try:
        payload = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="Invalid JSON payload")
    token = str(payload.get("token", "")).strip()
    answer = str(payload.get("answer", "")).strip()
    result = await verify_captcha_challenge(user_id, token, answer)
    status_code = 200 if result.get("ok") else 400
    return web.json_response(result, status=status_code)


async def withdrawals_handler(request):
    user = await authenticated_user(request)
    user_id = int(user["id"])

    if request.method == "GET":
        items = await list_user_withdrawals(user_id)
        min_amt_raw = await get_app_setting("min_withdrawal_amount") or "10"
        try:
            min_amt = max(1, int(min_amt_raw))
        except ValueError:
            min_amt = 10
        freeze_info = await get_user_freeze_info(user_id)
        return web.json_response({
            "ok": True,
            "min_amount": min_amt,
            "frozen": bool(freeze_info.get("frozen")),
            "freeze_reason": freeze_info.get("reason"),
            "withdrawals": items,
        })

    if await is_user_frozen(user_id):
        freeze_info = await get_user_freeze_info(user_id)
        return web.json_response(
            {
                "ok": False,
                "error": "account_frozen",
                "reason": freeze_info.get("reason"),
            },
            status=403,
        )

    try:
        payload = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="Invalid JSON payload")

    try:
        amount = int(payload.get("amount", 0))
    except (ValueError, TypeError):
        raise web.HTTPBadRequest(text="Invalid amount")

    method = str(payload.get("method", "stars")).strip()
    destination = str(payload.get("destination", "")).strip()
    request_id = str(payload.get("request_id", "")).strip()
    if request_id and not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", request_id):
        raise web.HTTPBadRequest(text="Invalid request_id")
    min_amt_raw = await get_app_setting("min_withdrawal_amount") or "10"
    try:
        min_amt = max(1, int(min_amt_raw))
    except ValueError:
        min_amt = 10

    res = await create_withdrawal_request(
        user_id, amount, method, destination,
        min_amount=min_amt, request_id=request_id or None,
    )
    if not res.get("ok"):
        return web.json_response(res, status=400)

    bot = request.app.get("bot")
    admin_chat_id = ADMIN_ID or int(os.getenv("ADMIN_ID", "0") or "0")
    admin_notified = False
    if bot and admin_chat_id and not res.get("duplicate"):
        uname = f"@{user.get('username')}" if user.get("username") else "—"
        fname = user.get("first_name") or "—"
        try:
            await bot.send_message(
                admin_chat_id,
                f"💸 Новая заявка на вывод #{res['withdrawal_id']}\n"
                f"Пользователь: {fname} ({uname})\n"
                f"Telegram ID: {user_id}\n"
                f"Сумма: {res['amount']} Stars\n"
                f"Способ: {res['method']}\n"
                f"Реквизиты: {res['destination']}",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="✅ Отметить выплаченным",
                        callback_data=f"wd:paid:{res['withdrawal_id']}",
                    ),
                    InlineKeyboardButton(
                        text="❌ Отклонить и вернуть",
                        callback_data=f"wd:reject:{res['withdrawal_id']}",
                    ),
                ]]),
            )
            admin_notified = True
        except Exception:
            logger.exception("Не удалось отправить уведомление о выводе админу %s", admin_chat_id)

    res["admin_notified"] = admin_notified
    return web.json_response(res, status=201)



async def task_complete_handler(request):
    user = await authenticated_user(request)
    user_id = int(user["id"])
    if await is_user_frozen(user_id):
        return web.json_response({"ok": False, "error": "account_frozen"}, status=403)
    try:
        task_id = int(request.match_info.get("task_id", "0"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid task id")

    task = await get_task(task_id)
    if not task or not bool(task[6]):
        raise web.HTTPNotFound(text="Task not found")
    task_type = str(task[7] or "proof")
    if task_type != "subscribe" or not task[8]:
        raise web.HTTPBadRequest(text="This task is not a subscription task")

    bot = request.app["bot"]
    try:
        member = await bot.get_chat_member(int(task[8]), user_id)
    except Exception:
        logger.exception("Could not verify subscription for task %s", task_id)
        return web.json_response(
            {"ok": False, "error": "subscription_check_unavailable",
             "message": "Не удалось проверить подписку. Попробуй позже."},
            status=503,
        )
    if not is_chat_member(member):
        return web.json_response(
            {"ok": False, "error": "not_subscribed",
             "message": "Подписка пока не найдена. Подпишись на канал и проверь ещё раз."},
            status=409,
        )

    result = await complete_direct_task(user_id, task_id, "subscribe")
    if not result.get("ok"):
        code = result.get("error")
        status = 409 if code in ("user_limit_reached", "limit_reached") else 400
        return web.json_response(result, status=status)
    return web.json_response(result)


async def leaderboard_handler(request):
    user = await authenticated_user(request)
    data = await get_leaderboard(int(user["id"]), limit=15)
    return web.json_response(data)


async def referral_leaderboard_handler(request):
    user = await authenticated_user(request)
    data = await get_referral_leaderboard(int(user["id"]), limit=15)
    return web.json_response(data)


async def start_api(bot):
    await init_extra_db()
    app = web.Application(
        middlewares=[cors_middleware, rate_limit_middleware],
        client_max_size=50 * 1024 * 1024,
    )
    app["bot"] = bot
    app["startup_preflight"] = await startup_preflight(bot)
    app.router.add_get("/api/health", health)
    app.router.add_get("/api/me", me)
    app.router.add_get("/api/leaderboard", leaderboard_handler)
    app.router.add_get("/api/referral-leaderboard", referral_leaderboard_handler)
    app.router.add_post("/api/tasks/{task_id}/complete", task_complete_handler)
    app.router.add_post("/api/captcha/new", captcha_new)
    app.router.add_post("/api/captcha/verify", captcha_verify)
    app.router.add_post("/api/submit/start", submit_start)
    app.router.add_post("/api/submit", submit)
    app.router.add_get("/api/withdrawals", withdrawals_handler)
    app.router.add_post("/api/withdrawals", withdrawals_handler)
    app.router.add_route("OPTIONS", "/{tail:.*}", health)
    runner = web.AppRunner(app)
    await runner.setup()
    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("API_PORT", "8080"))
    site = web.TCPSite(runner, host, port)
    await site.start()
    print(f"MOROZWAY API запущен: {host}:{port}")
    return runner
