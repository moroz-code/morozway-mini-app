import os

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.subscriptions import chat_member_status_value

from bot.extended_db import (
    create_task, get_tasks, get_task,
    update_task, toggle_task, delete_task
)

ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
tasks_admin_router = Router()
waiting = {}


def is_admin(user):
    return bool(user and ADMIN_ID and user.id == ADMIN_ID)


def panel_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Создать задание", callback_data="taskadm:add")
    kb.button(text="📋 Список заданий", callback_data="taskadm:list")
    kb.adjust(1)
    return kb.as_markup()


def task_keyboard(task):
    task_id, title, description, comment, reward, screenshots, active = task[:7]
    kb = InlineKeyboardBuilder()
    kb.button(
        text="✏️ Редактировать",
        callback_data=f"taskadm:edit:{task_id}"
    )
    kb.button(
        text=("🔴 Выключить" if active else "🟢 Включить"),
        callback_data=f"taskadm:toggle:{task_id}"
    )
    kb.button(
        text="🗑 Удалить",
        callback_data=f"taskadm:delete:{task_id}"
    )
    kb.button(text="⬅️ К списку", callback_data="taskadm:list")
    kb.adjust(1)
    return kb.as_markup()


def input_help():
    return (
        "Отправь данные одним сообщением:\n\n"
        "Название: Название задания\n"
        "Описание: Инструкция для пользователя\n"
        "Тип: proof | subscribe | open_bot\n"
        "Текст: Текст комментария (для proof)\n"
        "Награда: 2\n"
        "Скриншотов: 10 (для proof)\n"
        "ID чата: -1001234567890 (для subscribe)\n"
        "Ссылка: https://t.me/channel (для subscribe)\n\n"
        "proof — проверка фото администратором; subscribe — проверка подписки Telegram (бот должен быть администратором канала); open_bot — награда после запуска MOROZWAY по deep link.\n"
        "Награда: от 0 до 1000. Скриншотов: от 1 до 20."
    )


def parse_task(text):
    fields = {}
    labels = {
        "Название:": "title",
        "Описание:": "description",
        "Тип:": "task_type",
        "Текст:": "comment",
        "Награда:": "reward",
        "Скриншотов:": "screenshots",
        "ID чата:": "target_chat_id",
        "Ссылка:": "target_url",
    }

    for line in text.splitlines():
        for label, key in labels.items():
            if line.startswith(label):
                fields[key] = line[len(label):].strip()
                break

    required = ("title", "description", "reward")
    if any(key not in fields for key in required):
        raise ValueError("Не заполнены название, описание или награда.")

    title = fields["title"]
    if not title or len(title) > 100:
        raise ValueError("Название должно содержать от 1 до 100 символов.")

    task_type = fields.get("task_type", "proof").strip().lower() or "proof"
    if task_type not in ("proof", "subscribe", "open_bot"):
        raise ValueError("Тип: proof, subscribe или open_bot.")
    reward = int(fields["reward"])
    if not 0 <= reward <= 1000:
        raise ValueError("Награда должна быть от 0 до 1000.")

    target_chat_id = None
    target_url = None
    comment = fields.get("comment", "")
    if task_type == "proof":
        if "comment" not in fields or "screenshots" not in fields:
            raise ValueError("Для proof обязательны Текст и Скриншотов.")
        screenshots = int(fields["screenshots"])
        if not 1 <= screenshots <= 20:
            raise ValueError("Количество скриншотов должно быть от 1 до 20.")
    elif task_type == "subscribe":
        if "target_chat_id" not in fields or "target_url" not in fields:
            raise ValueError("Для subscribe обязательны ID чата и ссылка.")
        target_chat_id = int(fields["target_chat_id"])
        if target_chat_id >= 0:
            raise ValueError("ID чата канала должен быть отрицательным, например -100...")
        target_url = fields["target_url"].strip()
        from urllib.parse import urlparse
        parsed = urlparse(target_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in ("t.me", "telegram.me")
            or not parsed.path.strip("/")
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Укажи HTTPS-ссылку на конкретный канал Telegram.")
        screenshots = 0
    else:
        screenshots = 0

    return (title, fields["description"], comment, reward, screenshots,
            task_type, target_chat_id, target_url)


@tasks_admin_router.message(Command("tasks"))
async def tasks_home(message: Message):
    if not is_admin(message.from_user):
        return
    await message.answer(
        "⚙️ Управление заданиями MOROZWAY",
        reply_markup=panel_keyboard()
    )


@tasks_admin_router.callback_query(F.data.startswith("taskadm:"))
async def task_actions(query: CallbackQuery):
    if not is_admin(query.from_user):
        await query.answer("Нет доступа", show_alert=True)
        return

    parts = query.data.split(":")
    action = parts[1]

    if action == "add":
        waiting[query.from_user.id] = ("add", None)
        await query.message.answer(input_help())
        await query.answer()
        return

    if action == "list":
        tasks = await get_tasks()
        if not tasks:
            await query.message.answer(
                "Пока заданий нет.",
                reply_markup=panel_keyboard()
            )
        else:
            await query.message.answer("📋 Список заданий:")
            for task in tasks:
                task_id, title, description, comment, reward, screenshots, active = task[:7]
                status = "🟢 Активно" if active else "🔴 Выключено"
                task_type = str(task[7] or "proof") if len(task) > 7 else "proof"
                target_chat_id = task[8] if len(task) > 8 else None
                target_url = task[9] if len(task) > 9 else None
                screenshot_label = str(screenshots) if task_type == "proof" else "—"
                await query.message.answer(
                    f"#{task_id} — {title}\n"
                    f"{status}\n"
                    f"Тип: {task_type}\n"
                    f"Чат: {target_chat_id or '—'}\n"
                    f"Ссылка: {target_url or '—'}\n"
                    f"Награда: {reward} ⭐\n"
                    f"Скриншотов: {screenshot_label}",
                    reply_markup=task_keyboard(task)
                )
        await query.answer()
        return

    if len(parts) < 3 or not parts[2].isdigit():
        await query.answer("Некорректный ID", show_alert=True)
        return

    task_id = int(parts[2])

    if action == "edit":
        task = await get_task(task_id)
        if not task:
            await query.answer("Задание не найдено", show_alert=True)
            return
        waiting[query.from_user.id] = ("edit", task_id)
        await query.message.answer(
            "Отправь новые данные задания.\n\n" + input_help()
        )
        await query.answer()
        return

    if action == "toggle":
        changed = await toggle_task(task_id)
        await query.answer(
            "Статус изменён" if changed else "Задание не найдено"
        )
        task = await get_task(task_id)
        if task:
            await query.message.answer(
                f"Задание #{task_id}: {'активно' if task[6] else 'выключено'}",
                reply_markup=task_keyboard(task)
            )
        return

    if action == "delete":
        changed = await delete_task(task_id)
        await query.answer(
            "Задание удалено" if changed else "Задание не найдено",
            show_alert=True
        )
        return

    await query.answer()


@tasks_admin_router.message(
    F.text,
    lambda message: bool(message.from_user and message.from_user.id in waiting),
)
async def receive_task_data(message: Message):
    if not is_admin(message.from_user):
        return

    state = waiting.get(message.from_user.id)
    if not state:
        return

    action, task_id = state

    try:
        title, description, comment, reward, screenshots, task_type, target_chat_id, target_url = parse_task(message.text)
        if task_type == "subscribe":
            try:
                bot_info = await message.bot.get_me()
                bot_member = await message.bot.get_chat_member(target_chat_id, bot_info.id)
            except Exception:
                await message.answer("Не удалось проверить канал. Убедись, что ID верный и бот добавлен в канал.")
                return
            if chat_member_status_value(bot_member) not in ("administrator", "creator"):
                await message.answer("Для проверки подписок добавь MOROZWAY-бота администратором целевого канала и повтори отправку.")
                return
        if action == "add":
            new_id = await create_task(
                title, description, comment, reward, screenshots,
                task_type, target_chat_id, target_url
            )
            result = f"✅ Задание #{new_id} создано."
        else:
            changed = await update_task(
                task_id, title, description, comment, reward, screenshots,
                task_type, target_chat_id, target_url
            )
            result = (
                f"✅ Задание #{task_id} обновлено."
                if changed else "Задание не найдено."
            )

        waiting.pop(message.from_user.id, None)
        await message.answer(result, reply_markup=panel_keyboard())

    except (ValueError, TypeError):
        await message.answer(
            "Не удалось разобрать данные. Проверь формат и числа.\n\n"
            + input_help()
        )
