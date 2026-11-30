"""Дополнения MOROZWAY: неизменяемый журнал, тикеты поддержки, карточка пользователя,
рейтинг активности для уровней и ограничение частоты запросов."""
import hashlib
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

import aiosqlite
from aiohttp import web

from bot.database import DB_PATH

LEDGER_TRIGGERS = (
    """CREATE TRIGGER IF NOT EXISTS transactions_no_update
       BEFORE UPDATE ON transactions
       BEGIN SELECT RAISE(ABORT, 'transactions are immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS transactions_no_delete
       BEFORE DELETE ON transactions
       BEGIN SELECT RAISE(ABORT, 'transactions are immutable'); END""",
)

SUPPORT_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS support_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'open',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS support_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        sender TEXT NOT NULL CHECK (sender IN ('user','admin')),
        body TEXT NOT NULL,
        delivered INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_tickets_user ON support_tickets(telegram_id)",
    "CREATE INDEX IF NOT EXISTS idx_support_msgs_ticket ON support_messages(ticket_id)",
)


def _now():
    return datetime.now(timezone.utc).isoformat()


async def init_hardening():
    async with aiosqlite.connect(DB_PATH) as db:
        for stmt in LEDGER_TRIGGERS + SUPPORT_SCHEMA:
            await db.execute(stmt)
        for idx in (
            "CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(telegram_id, id)",
            "CREATE INDEX IF NOT EXISTS idx_users_blocked ON users(is_blocked, is_frozen)",
        ):
            await db.execute(idx)
        await db.commit()


# ---------- поддержка ----------
async def create_ticket(telegram_id: int, body: str) -> int:
    """Новое сообщение дописывается в открытое обращение пользователя, иначе создаётся новое."""
    now = _now()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute(
            "SELECT id FROM support_tickets WHERE telegram_id=? AND status='open' ORDER BY id DESC LIMIT 1",
            (telegram_id,))
        row = await cur.fetchone()
        if row:
            tid = row[0]
            await db.execute("UPDATE support_tickets SET updated_at=? WHERE id=?", (now, tid))
        else:
            cur = await db.execute(
                "INSERT INTO support_tickets(telegram_id,status,created_at,updated_at) VALUES(?,?,?,?)",
                (telegram_id, "open", now, now))
            tid = cur.lastrowid
        await db.execute(
            "INSERT INTO support_messages(ticket_id,sender,body,created_at) VALUES(?,?,?,?)",
            (tid, "user", body, now))
        await db.commit()
    return tid


async def get_ticket(ticket_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, telegram_id, status FROM support_tickets WHERE id=?", (ticket_id,))
        row = await cur.fetchone()
    return {"id": row[0], "telegram_id": row[1], "status": row[2]} if row else None


async def add_admin_reply(ticket_id: int, body: str, delivered: bool):
    now = _now()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO support_messages(ticket_id,sender,body,delivered,created_at) VALUES(?,?,?,?,?)",
            (ticket_id, "admin", body, 1 if delivered else 0, now))
        await db.execute("UPDATE support_tickets SET updated_at=? WHERE id=?", (now, ticket_id))
        await db.commit()


async def close_ticket(ticket_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "UPDATE support_tickets SET status='closed', updated_at=? WHERE id=? AND status='open'",
            (_now(), ticket_id))
        await db.commit()
        return cur.rowcount > 0


async def ticket_history(ticket_id: int, limit: int = 20):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT sender, body, delivered, created_at FROM support_messages "
            "WHERE ticket_id=? ORDER BY id DESC LIMIT ?", (ticket_id, limit))
        rows = await cur.fetchall()
    return [dict(sender=r[0], body=r[1], delivered=bool(r[2]), created_at=r[3]) for r in reversed(rows)]


# ---------- карточка пользователя ----------
async def user_card(telegram_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT telegram_id, username, first_name, created_at, balance, is_activated, "
            "is_blocked, COALESCE(is_frozen,0), referred_by FROM users WHERE telegram_id=?",
            (telegram_id,))
        u = await cur.fetchone()
        if not u:
            return None
        refs = (await (await db.execute(
            "SELECT COUNT(*) FROM users WHERE referred_by=? AND is_activated=1", (telegram_id,))).fetchone())[0]
        pending = (await (await db.execute(
            "SELECT COUNT(*) FROM users WHERE referred_by=? AND is_activated=0", (telegram_id,))).fetchone())[0]
        tasks = (await (await db.execute(
            "SELECT COUNT(*) FROM task_completions WHERE telegram_id=?", (telegram_id,))).fetchone())[0]
        wd = (await (await db.execute(
            "SELECT COUNT(*) FROM withdrawals WHERE telegram_id=?", (telegram_id,))).fetchone())[0]
    status = ("blocked" if u[6] else "frozen" if u[7] else "active" if u[5] else "not_activated")
    return {"id": u[0], "username": u[1], "first_name": u[2], "created_at": u[3],
            "balance": u[4], "status": status, "referred_by": u[8],
            "referrals": refs, "referrals_pending": pending,
            "tasks_done": tasks, "withdrawals": wd}


async def user_history(telegram_id: int, limit: int = 15):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, amount, operation, description, created_at FROM transactions "
            "WHERE telegram_id=? ORDER BY id DESC LIMIT ?", (telegram_id, limit))
        return [dict(id=r[0], amount=r[1], operation=r[2], description=r[3], created_at=r[4])
                for r in await cur.fetchall()]


async def user_referrals(telegram_id: int, limit: int = 20):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT telegram_id, username, is_activated, is_blocked, created_at FROM users "
            "WHERE referred_by=? ORDER BY created_at DESC LIMIT ?", (telegram_id, limit))
        return [dict(id=r[0], username=r[1], activated=bool(r[2]), blocked=bool(r[3]),
                     created_at=r[4]) for r in await cur.fetchall()]


async def balance_mismatches(limit: int = 20):
    """Антифрод: баланс не совпадает с суммой журнала операций."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT u.telegram_id, u.balance, COALESCE(SUM(t.amount),0) s FROM users u "
            "LEFT JOIN transactions t ON t.telegram_id=u.telegram_id "
            "GROUP BY u.telegram_id HAVING u.balance != s LIMIT ?", (limit,))
        return [dict(id=r[0], balance=r[1], ledger=r[2]) for r in await cur.fetchall()]


# ---------- уровни ----------
async def activity_score(telegram_id: int) -> int:
    """Единые критерии для всех: 5 очков за активного реферала, 3 за выполненное задание."""
    c = await user_card(telegram_id)
    if not c:
        return 0
    return c["referrals"] * 5 + c["tasks_done"] * 3


# ---------- ограничение частоты ----------
_hits = defaultdict(deque)
RATE_LIMIT = 60      # запросов
RATE_WINDOW = 60.0   # секунд


@web.middleware
async def rate_limit_middleware(request, handler):
    if request.method != "OPTIONS" and request.path.startswith("/api/") and request.path != "/api/health":
        raw = request.headers.get("X-Telegram-Init-Data", "")
        key = hashlib.sha256(raw.encode()).hexdigest() if raw else (request.remote or "anon")
        now = time.monotonic()
        q = _hits[key]
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return web.json_response({"error": "rate_limited"}, status=429,
                                     headers={"Retry-After": "30"})
        q.append(now)
        if len(_hits) > 5000:
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > RATE_WINDOW]:
                _hits.pop(k, None)
    return await handler(request)
