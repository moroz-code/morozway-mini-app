import os
import hashlib
import json
import secrets
import time
from datetime import datetime, timezone

import aiosqlite

DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "database",
    "freestars.db"
)
REFERRAL_REWARD = 2  # стандартная награда по требованиям


async def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                referral_code TEXT NOT NULL UNIQUE,
                referred_by INTEGER,
                balance INTEGER NOT NULL DEFAULT 0,
                is_activated INTEGER NOT NULL DEFAULT 0,
                captcha_passed INTEGER NOT NULL DEFAULT 0,
                is_blocked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (referred_by) REFERENCES users(telegram_id)
            )
        """)

        columns = await (await db.execute(
            "PRAGMA table_info(users)"
        )).fetchall()
        column_names = [column[1] for column in columns]

        if "is_activated" not in column_names:
            await db.execute(
                "ALTER TABLE users ADD COLUMN is_activated INTEGER NOT NULL DEFAULT 0"
            )

        if "captcha_passed" not in column_names:
            await db.execute(
                "ALTER TABLE users ADD COLUMN captcha_passed INTEGER NOT NULL DEFAULT 0"
            )

        # Безопасная миграция: добавляем is_blocked, если колонки ещё нет.
        # Существующие данные и строки не затрагиваются.
        if "is_blocked" not in column_names:
            await db.execute(
                "ALTER TABLE users ADD COLUMN is_blocked INTEGER NOT NULL DEFAULT 0"
            )
        if "is_frozen" not in column_names:
            await db.execute(
                "ALTER TABLE users ADD COLUMN is_frozen INTEGER NOT NULL DEFAULT 0"
            )
        if "frozen_reason" not in column_names:
            await db.execute(
                "ALTER TABLE users ADD COLUMN frozen_reason TEXT"
            )
        await db.execute("""
            CREATE TABLE IF NOT EXISTS captcha_challenges (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                options_json TEXT NOT NULL,
                answer_hash TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                expires_at REAL NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(telegram_id)
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_captcha_user ON captcha_challenges(user_id)"
        )
        await db.execute("""
            CREATE TABLE IF NOT EXISTS withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                method TEXT NOT NULL,
                destination TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'created',
                admin_comment TEXT,
                operation_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (telegram_id) REFERENCES users(telegram_id)
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_withdrawals_user ON withdrawals(telegram_id)"
        )
        await db.execute("""
            CREATE TABLE IF NOT EXISTS fraud_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                related_user_id INTEGER,
                category TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'medium',
                details TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                FOREIGN KEY (telegram_id) REFERENCES users(telegram_id)
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_fraud_user ON fraud_reports(telegram_id)"
        )
        await db.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                price INTEGER NOT NULL DEFAULT 10,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS case_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                reward_type TEXT NOT NULL DEFAULT 'stars',
                reward_amount INTEGER NOT NULL DEFAULT 0,
                weight INTEGER NOT NULL DEFAULT 10,
                FOREIGN KEY (case_id) REFERENCES cases(id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS case_openings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                case_id INTEGER NOT NULL,
                reward_title TEXT NOT NULL,
                reward_amount INTEGER NOT NULL DEFAULT 0,
                price_paid INTEGER NOT NULL DEFAULT 0,
                operation_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                FOREIGN KEY (telegram_id) REFERENCES users(telegram_id)
            )
        """)
        cur_cases = await db.execute("SELECT COUNT(*) FROM cases")
        if int((await cur_cases.fetchone())[0]) == 0:
            now_s4 = datetime.now(timezone.utc).isoformat()
            c_cur = await db.execute(
                """
                INSERT INTO cases (title, description, price, is_active, created_at)
                VALUES ('Стартовый кейс', 'Случайная награда в Stars', 10, 1, ?)
                """,
                (now_s4,),
            )
            cid = c_cur.lastrowid
            await db.executemany(
                """
                INSERT INTO case_rewards (case_id, title, reward_type, reward_amount, weight)
                VALUES (?, ?, 'stars', ?, ?)
                """,
                [
                    (cid, "5 Stars", 5, 45),
                    (cid, "10 Stars", 10, 30),
                    (cid, "25 Stars", 25, 18),
                    (cid, "50 Stars", 50, 7),
                ],
            )

        await db.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                operation TEXT NOT NULL,
                description TEXT NOT NULL,
                operation_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                FOREIGN KEY (telegram_id) REFERENCES users(telegram_id)
            )
        """)

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_referred_by
            ON users(referred_by)
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS required_chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL UNIQUE,
                title TEXT NOT NULL,
                invite_link TEXT NOT NULL,
                chat_type TEXT NOT NULL DEFAULT 'channel',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        await db.commit()


async def register_user(telegram_id, username, first_name, referral_code=None):
    now = datetime.now(timezone.utc).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute(
            "SELECT referral_code, is_activated FROM users WHERE telegram_id = ?",
            (telegram_id,)
        )
        existing = await cursor.fetchone()

        if existing:
            await db.execute(
                "UPDATE users SET username = ?, first_name = ? WHERE telegram_id = ?",
                (username, first_name, telegram_id)
            )
            await db.commit()
            return {
                "is_new": False,
                "referral_code": existing[0],
                "is_activated": bool(existing[1])
            }

        referrer_id = None

        if referral_code:
            cursor = await db.execute(
                "SELECT telegram_id FROM users WHERE referral_code = ?",
                (referral_code,)
            )
            referrer = await cursor.fetchone()

            if referrer and referrer[0] != telegram_id:
                referrer_id = referrer[0]

        while True:
            new_code = secrets.token_hex(6)
            cursor = await db.execute(
                "SELECT 1 FROM users WHERE referral_code = ?",
                (new_code,)
            )
            if not await cursor.fetchone():
                break

        await db.execute("""
            INSERT INTO users
            (telegram_id, username, first_name, referral_code,
             referred_by, balance, is_activated, created_at)
            VALUES (?, ?, ?, ?, ?, 0, 0, ?)
        """, (
            telegram_id, username, first_name,
            new_code, referrer_id, now
        ))

        await db.commit()

        return {
            "is_new": True,
            "referral_code": new_code,
            "is_activated": False
        }


async def activate_user(telegram_id):
    now = datetime.now(timezone.utc).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute(
            "SELECT referred_by, is_activated FROM users WHERE telegram_id = ?",
            (telegram_id,)
        )
        user = await cursor.fetchone()

        if not user:
            await db.rollback()
            return False

        referrer_id, activated = user

        if activated:
            await db.commit()
            return False

        await db.execute(
            "UPDATE users SET is_activated = 1 WHERE telegram_id = ?",
            (telegram_id,)
        )

        if referrer_id is not None:
            setting_cursor = await db.execute(
                "SELECT value FROM app_settings WHERE key='referral_reward'"
            )
            setting_row = await setting_cursor.fetchone()
            try:
                referral_reward = max(0, min(1000, int(setting_row[0]))) if setting_row else REFERRAL_REWARD
            except (ValueError, TypeError):
                referral_reward = REFERRAL_REWARD

            cursor = await db.execute("""
                INSERT OR IGNORE INTO transactions
                (telegram_id, amount, operation, description, operation_key, created_at)
                VALUES (?, ?, 'referral', 'Награда за приглашённого друга', ?, ?)
            """, (
                referrer_id,
                referral_reward,
                f"referral:{telegram_id}",
                now
            ))

            if cursor.rowcount == 1:
                await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE telegram_id = ?",
                    (referral_reward, referrer_id)
                )

        await db.commit()
        return True


async def get_user_stats(telegram_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT
                balance,
                referral_code,
                (SELECT COUNT(*) FROM users
                 WHERE referred_by = users_main.telegram_id
                 AND is_activated = 1)
            FROM users AS users_main
            WHERE telegram_id = ?
        """, (telegram_id,))

        row = await cursor.fetchone()

        if not row:
            return None

        cursor = await db.execute("""
            SELECT COALESCE(SUM(amount), 0)
            FROM transactions
            WHERE telegram_id = ? AND operation = 'referral'
        """, (telegram_id,))

        earned = (await cursor.fetchone())[0]

        return {
            "balance": row[0],
            "referral_code": row[1],
            "referral_count": row[2],
            "referral_earned": earned
        }


async def set_captcha_passed(telegram_id, passed=True):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET captcha_passed = ? WHERE telegram_id = ?",
            (1 if passed else 0, telegram_id)
        )
        await db.commit()


async def has_captcha_passed(telegram_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT captcha_passed FROM users WHERE telegram_id = ?",
            (telegram_id,)
        )
        row = await cursor.fetchone()
        return bool(row and row[0])


async def set_app_setting(key, value):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO app_settings (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (key, value))
        await db.commit()


async def get_app_setting(key):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (key,)
        )
        row = await cursor.fetchone()
        return row[0] if row else None


async def is_user_blocked(telegram_id: int) -> bool:
    """Проверка блокировки пользователя. Отсутствующий пользователь = не заблокирован."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT is_blocked FROM users WHERE telegram_id = ?",
            (telegram_id,)
        )
        row = await cursor.fetchone()
        return bool(row and row[0])


async def block_user(telegram_id: int) -> bool:
    """Блокирует пользователя. Возвращает True, если пользователь существовал."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "UPDATE users SET is_blocked = 1 WHERE telegram_id = ?",
            (telegram_id,)
        )
        await db.commit()
        return cursor.rowcount > 0


async def unblock_user(telegram_id: int) -> bool:
    """Разблокирует пользователя. Возвращает True, если пользователь существовал."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "UPDATE users SET is_blocked = 0 WHERE telegram_id = ?",
            (telegram_id,)
        )
        await db.commit()
        return cursor.rowcount > 0


async def get_user_brief(telegram_id: int):
    """Краткая информация о пользователе для админ-команд и поддержки."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT telegram_id, username, first_name, balance,
                   is_activated, is_blocked, referral_code
            FROM users WHERE telegram_id = ?
            """,
            (telegram_id,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return {
            "telegram_id": row[0],
            "username": row[1],
            "first_name": row[2],
            "balance": row[3],
            "is_activated": bool(row[4]),
            "is_blocked": bool(row[5]),
            "referral_code": row[6],
        }


async def is_user_frozen(telegram_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COALESCE(is_frozen, 0) FROM users WHERE telegram_id = ?",
            (telegram_id,),
        ) as cur:
            row = await cur.fetchone()
            return bool(row and row[0])


async def set_user_frozen(telegram_id: int, frozen: bool, reason: str | None = None) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "UPDATE users SET is_frozen = ?, frozen_reason = ? WHERE telegram_id = ?",
            (1 if frozen else 0, (reason or "").strip() or None if frozen else None, telegram_id),
        )
        await db.commit()
        return cur.rowcount > 0


async def get_user_freeze_info(telegram_id: int) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COALESCE(is_frozen, 0), frozen_reason FROM users WHERE telegram_id = ?",
            (telegram_id,),
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return {"frozen": False, "reason": None}
            return {"frozen": bool(row[0]), "reason": row[1]}


def _hash_captcha_answer(token: str, answer: str) -> str:
    normalized = answer.strip().lower()
    return hashlib.sha256(f"{token}:{normalized}".encode("utf-8")).hexdigest()


async def create_captcha_challenge(user_id: int, ttl_seconds: int = 120, max_attempts: int = 3) -> dict:
    now_ts = time.time()
    now_iso = datetime.now(timezone.utc).isoformat()
    a = secrets.randbelow(8) + 2
    b = secrets.randbelow(8) + 1
    op_plus = secrets.randbelow(2) == 0
    if op_plus:
        question = f"Сколько будет {a} + {b}?"
        correct = str(a + b)
    else:
        if a < b:
            a, b = b, a
        question = f"Сколько будет {a} - {b}?"
        correct = str(a - b)

    distractors = set()
    correct_int = int(correct)
    while len(distractors) < 3:
        delta = secrets.randbelow(5) + 1
        cand = correct_int + (delta if secrets.randbelow(2) == 0 else -delta)
        if cand >= 0 and str(cand) != correct:
            distractors.add(str(cand))

    options = [correct] + list(distractors)
    secrets.SystemRandom().shuffle(options)
    token = secrets.token_urlsafe(24)
    answer_hash = _hash_captcha_answer(token, correct)
    expires_at = now_ts + max(30, min(600, int(ttl_seconds)))

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute(
            "DELETE FROM captcha_challenges WHERE user_id = ? AND (used_at IS NOT NULL OR expires_at < ?)",
            (user_id, now_ts),
        )
        await db.execute(
            """
            INSERT INTO captcha_challenges
            (token, user_id, question, options_json, answer_hash, attempts, max_attempts, expires_at, used_at, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?, NULL, ?)
            """,
            (
                token,
                user_id,
                question,
                json.dumps(options, ensure_ascii=False),
                answer_hash,
                max(1, min(10, int(max_attempts))),
                expires_at,
                now_iso,
            ),
        )
        await db.commit()

    return {
        "token": token,
        "question": question,
        "options": options,
        "expires_in": int(expires_at - now_ts),
        "max_attempts": max(1, min(10, int(max_attempts))),
    }


async def verify_captcha_challenge(user_id: int, token: str, answer: str) -> dict:
    if not token or not answer:
        return {"ok": False, "error": "invalid_input", "message": "Укажите токен и вариант ответа"}

    now_ts = time.time()
    now_iso = datetime.now(timezone.utc).isoformat()
    submitted_hash = _hash_captcha_answer(token.strip(), str(answer))

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        async with db.execute(
            """
            SELECT user_id, answer_hash, attempts, max_attempts, expires_at, used_at
            FROM captcha_challenges
            WHERE token = ?
            """,
            (token.strip(),),
        ) as cur:
            row = await cur.fetchone()

        if not row:
            return {"ok": False, "error": "token_not_found", "message": "CAPTCHA-токен не найден"}

        owner_id, expected_hash, attempts, max_attempts, expires_at, used_at = row
        if int(owner_id) != int(user_id):
            return {"ok": False, "error": "token_owner_mismatch", "message": "Токен принадлежит другому пользователю"}

        if used_at is not None:
            return {"ok": False, "error": "token_already_used", "message": "Этот токен уже использован"}

        if now_ts > float(expires_at):
            await db.execute(
                "UPDATE captcha_challenges SET used_at = ? WHERE token = ? AND used_at IS NULL",
                (f"expired:{now_iso}", token.strip()),
            )
            await db.commit()
            return {"ok": False, "error": "captcha_expired", "message": "Время действия CAPTCHA истекло"}

        next_attempts = int(attempts) + 1
        if not secrets.compare_digest(expected_hash, submitted_hash):
            exhausted = next_attempts >= int(max_attempts)
            await db.execute(
                """
                UPDATE captcha_challenges
                SET attempts = ?, used_at = CASE WHEN ? THEN ? ELSE used_at END
                WHERE token = ? AND used_at IS NULL
                """,
                (next_attempts, 1 if exhausted else 0, f"exhausted:{now_iso}", token.strip()),
            )
            await db.commit()
            if exhausted:
                return {"ok": False, "error": "max_attempts_exceeded", "message": "Превышен лимит попыток CAPTCHA"}
            return {
                "ok": False,
                "error": "wrong_answer",
                "message": "Неверный ответ",
                "attempts_left": int(max_attempts) - next_attempts,
            }

        cur = await db.execute(
            """
            UPDATE captcha_challenges
            SET attempts = ?, used_at = ?
            WHERE token = ? AND used_at IS NULL
            """,
            (next_attempts, now_iso, token.strip()),
        )
        if cur.rowcount == 0:
            await db.rollback()
            return {"ok": False, "error": "token_already_used", "message": "Этот токен уже использован"}

        await db.execute(
            "UPDATE users SET captcha_passed = 1, is_activated = 1 WHERE telegram_id = ?",
            (user_id,),
        )
        await db.commit()
        return {"ok": True, "captcha_passed": True, "is_activated": True, "activated_at": now_iso}


async def apply_balance_operation(
    telegram_id: int,
    amount: int,
    operation: str,
    description: str,
    operation_key: str,
    allow_negative: bool = False,
) -> dict:
    amount_int = int(amount)
    if amount_int == 0:
        return {"ok": False, "error": "zero_amount", "message": "Сумма операции не может быть равна 0"}
    if not operation_key or not str(operation_key).strip():
        return {"ok": False, "error": "missing_operation_key", "message": "Не указан ключ операции"}

    now_iso = datetime.now(timezone.utc).isoformat()
    key_clean = str(operation_key).strip()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                "SELECT id, amount, operation FROM transactions WHERE operation_key = ?",
                (key_clean,),
            ) as cur:
                existing = await cur.fetchone()
            if existing:
                async with db.execute(
                    "SELECT balance FROM users WHERE telegram_id = ?",
                    (telegram_id,),
                ) as bcur:
                    brow = await bcur.fetchone()
                await db.commit()
                return {
                    "ok": True,
                    "duplicate": True,
                    "transaction_id": existing[0],
                    "balance": int(brow[0]) if brow else 0,
                }

            async with db.execute(
                "SELECT balance FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ) as cur:
                urow = await cur.fetchone()
            if not urow:
                await db.rollback()
                return {"ok": False, "error": "user_not_found", "message": "Пользователь не найден"}

            current_balance = int(urow[0])
            new_balance = current_balance + amount_int
            if new_balance < 0 and not allow_negative:
                await db.rollback()
                return {
                    "ok": False,
                    "error": "insufficient_balance",
                    "message": "Недостаточно средств на балансе",
                    "balance": current_balance,
                }

            cur = await db.execute(
                """
                INSERT INTO transactions
                (telegram_id, amount, operation, description, operation_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (telegram_id, amount_int, operation, description, key_clean, now_iso),
            )
            tx_id = cur.lastrowid

            await db.execute(
                "UPDATE users SET balance = ? WHERE telegram_id = ?",
                (new_balance, telegram_id),
            )
            await db.commit()
            return {
                "ok": True,
                "duplicate": False,
                "transaction_id": tx_id,
                "balance": new_balance,
            }
        except Exception:
            await db.rollback()
            raise


async def record_fraud_report(
    telegram_id: int,
    category: str,
    details: str,
    severity: str = "medium",
    related_user_id: int | None = None,
) -> int:
    now_iso = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        cur = await db.execute(
            """
            INSERT INTO fraud_reports
            (telegram_id, related_user_id, category, severity, details, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'open', ?)
            """,
            (telegram_id, related_user_id, category, severity, details, now_iso),
        )
        await db.commit()
        return int(cur.lastrowid)


async def create_withdrawal_request(
    telegram_id: int,
    amount: int,
    method: str,
    destination: str,
    min_amount: int = 10,
) -> dict:
    amount_int = int(amount)
    if amount_int < max(1, int(min_amount)):
        return {
            "ok": False,
            "error": "below_minimum",
            "message": f"Минимальная сумма вывода: {max(1, int(min_amount))}",
        }
    method_clean = (method or "stars").strip()[:40]
    dest_clean = (destination or "").strip()[:160]
    if not dest_clean:
        return {"ok": False, "error": "missing_destination", "message": "Укажите реквизиты или получателя"}

    req_token = secrets.token_hex(8)
    op_key = f"withdrawal_hold:{telegram_id}:{req_token}"
    now_iso = datetime.now(timezone.utc).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                "SELECT balance FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ) as cur:
                urow = await cur.fetchone()
            if not urow:
                await db.rollback()
                return {"ok": False, "error": "user_not_found", "message": "Пользователь не найден"}

            bal = int(urow[0])
            if bal < amount_int:
                await db.rollback()
                return {"ok": False, "error": "insufficient_balance", "message": "Недостаточно средств"}

            new_bal = bal - amount_int
            await db.execute(
                "UPDATE users SET balance = ? WHERE telegram_id = ?",
                (new_bal, telegram_id),
            )
            await db.execute(
                """
                INSERT INTO transactions
                (telegram_id, amount, operation, description, operation_key, created_at)
                VALUES (?, ?, 'withdrawal_hold', ?, ?, ?)
                """,
                (
                    telegram_id,
                    -amount_int,
                    f"Резерв под заявку на вывод ({method_clean})",
                    op_key,
                    now_iso,
                ),
            )
            wcur = await db.execute(
                """
                INSERT INTO withdrawals
                (telegram_id, amount, method, destination, status, admin_comment, operation_key, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'created', NULL, ?, ?, ?)
                """,
                (telegram_id, amount_int, method_clean, dest_clean, op_key, now_iso, now_iso),
            )
            wid = int(wcur.lastrowid)
            await db.commit()
            return {
                "ok": True,
                "withdrawal_id": wid,
                "status": "created",
                "amount": amount_int,
                "method": method_clean,
                "destination": dest_clean,
                "balance": new_bal,
                "created_at": now_iso,
            }
        except Exception:
            await db.rollback()
            raise


async def review_withdrawal_request(
    withdrawal_id: int,
    admin_id: int,
    action: str,
    comment: str | None = None,
) -> dict:
    """Фиксирует ручную выплату или отклоняет заявку с возвратом резерва."""
    action_clean = str(action or "").strip().lower()
    if action_clean not in ("paid", "reject"):
        return {"ok": False, "error": "invalid_action"}

    now_iso = datetime.now(timezone.utc).isoformat()
    comment_clean = (str(comment).strip()[:500] if comment else None)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await (
                await db.execute(
                    "SELECT telegram_id, amount, status FROM withdrawals WHERE id=?",
                    (int(withdrawal_id),),
                )
            ).fetchone()
            if not row:
                await db.rollback()
                return {"ok": False, "error": "not_found"}

            telegram_id, amount, status = int(row[0]), int(row[1]), str(row[2])
            if status != "created":
                await db.rollback()
                return {"ok": False, "error": "already_reviewed", "status": status}

            if action_clean == "reject":
                await db.execute(
                    "UPDATE users SET balance=balance+? WHERE telegram_id=?",
                    (amount, telegram_id),
                )
                await db.execute(
                    """
                    INSERT OR IGNORE INTO transactions
                    (telegram_id, amount, operation, description, operation_key, created_at)
                    VALUES (?, ?, 'withdrawal_refund', ?, ?, ?)
                    """,
                    (
                        telegram_id,
                        amount,
                        f"Возврат по отклонённой заявке на вывод #{withdrawal_id}",
                        f"withdrawal_refund:{int(withdrawal_id)}",
                        now_iso,
                    ),
                )
                new_status = "rejected"
            else:
                new_status = "paid"

            await db.execute(
                """
                UPDATE withdrawals
                SET status=?, admin_comment=?, updated_at=?
                WHERE id=? AND status='created'
                """,
                (new_status, comment_clean, now_iso, int(withdrawal_id)),
            )
            balance_row = await (
                await db.execute(
                    "SELECT balance FROM users WHERE telegram_id=?",
                    (telegram_id,),
                )
            ).fetchone()
            await db.commit()
            return {
                "ok": True,
                "withdrawal_id": int(withdrawal_id),
                "telegram_id": telegram_id,
                "amount": amount,
                "status": new_status,
                "balance": int(balance_row[0]) if balance_row else 0,
                "admin_id": int(admin_id),
            }
        except Exception:
            await db.rollback()
            raise


async def get_pending_withdrawals(limit: int = 10) -> list[dict]:
    """Возвращает только ожидающие ручной обработки заявки на вывод."""
    safe_limit = max(1, min(50, int(limit)))
    async with aiosqlite.connect(DB_PATH) as db:
        rows = await (
            await db.execute(
                """
                SELECT id, telegram_id, amount, method, destination, created_at
                FROM withdrawals
                WHERE status='created'
                ORDER BY id ASC
                LIMIT ?
                """,
                (safe_limit,),
            )
        ).fetchall()
    return [
        {
            "id": int(row[0]),
            "telegram_id": int(row[1]),
            "amount": int(row[2]),
            "method": row[3],
            "destination": row[4],
            "created_at": row[5],
        }
        for row in rows
    ]


async def list_user_withdrawals(telegram_id: int, limit: int = 20) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            """
            SELECT id, amount, method, destination, status, admin_comment, created_at, updated_at
            FROM withdrawals
            WHERE telegram_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (telegram_id, max(1, min(100, int(limit)))),
        ) as cur:
            rows = await cur.fetchall()
    return [
        {
            "id": r[0],
            "amount": r[1],
            "method": r[2],
            "destination": r[3],
            "status": r[4],
            "admin_comment": r[5],
            "created_at": r[6],
            "updated_at": r[7],
        }
        for r in rows
    ]


LEVEL_TIERS = [
    ("Бронза", 0, 50),
    ("Серебро", 50, 200),
    ("Золото", 200, 500),
    ("Платина", 500, 1000),
    ("Алмаз", 1000, None),
]


def compute_user_level(score: int) -> dict:
    pts = max(0, int(score))
    current_name, floor_pts, ceil_pts = LEVEL_TIERS[0]
    next_name = None
    for idx, (name, low, high) in enumerate(LEVEL_TIERS):
        if pts >= low:
            current_name, floor_pts, ceil_pts = name, low, high
            next_name = LEVEL_TIERS[idx + 1][0] if idx + 1 < len(LEVEL_TIERS) else None
    if ceil_pts is None:
        progress_pct = 100
        to_next = 0
    else:
        span = max(1, ceil_pts - floor_pts)
        progress_pct = max(0, min(100, int(((pts - floor_pts) / span) * 100)))
        to_next = max(0, ceil_pts - pts)
    return {
        "level": current_name,
        "points": pts,
        "next_level": next_name,
        "points_to_next": to_next,
        "progress_pct": progress_pct,
    }


async def list_cases_with_rewards(active_only: bool = True) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        sql = "SELECT id, title, description, price, is_active FROM cases"
        if active_only:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY id ASC"
        cases = await (await db.execute(sql)).fetchall()
        rewards_rows = await (
            await db.execute("SELECT id, case_id, title, reward_type, reward_amount, weight FROM case_rewards ORDER BY id ASC")
        ).fetchall()

    by_case = {}
    total_w_by_case = {}
    for rid, cid, rtitle, rtype, ramt, w in rewards_rows:
        cid_i = int(cid)
        w_i = max(1, int(w))
        by_case.setdefault(cid_i, []).append({
            "id": int(rid),
            "title": rtitle,
            "reward_type": rtype,
            "reward_amount": int(ramt),
            "weight": w_i,
        })
        total_w_by_case[cid_i] = total_w_by_case.get(cid_i, 0) + w_i

    out = []
    for cid, title, desc, price, active in cases:
        cid_i = int(cid)
        tot_w = total_w_by_case.get(cid_i, 0)
        items = []
        for item in by_case.get(cid_i, []):
            chance = round((item["weight"] / tot_w) * 100, 1) if tot_w > 0 else 0.0
            items.append({**item, "chance_pct": chance})
        out.append({
            "id": cid_i,
            "title": title,
            "description": desc,
            "price": int(price),
            "is_active": bool(active),
            "rewards": items,
        })
    return out


async def open_case_atomic(telegram_id: int, case_id: int) -> dict:
    now_iso = datetime.now(timezone.utc).isoformat()
    op_token = secrets.token_hex(8)
    spend_key = f"case_open:{telegram_id}:{op_token}"
    reward_key = f"case_reward:{telegram_id}:{op_token}"

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")
        try:
            urow = await (
                await db.execute(
                    "SELECT balance, COALESCE(is_blocked, 0), COALESCE(is_frozen, 0), frozen_reason FROM users WHERE telegram_id = ?",
                    (telegram_id,),
                )
            ).fetchone()
            if not urow:
                await db.rollback()
                return {"ok": False, "error": "user_not_found", "message": "Пользователь не найден"}
            bal, is_blk, is_frz, frz_reason = int(urow[0]), bool(urow[1]), bool(urow[2]), urow[3]
            if is_blk:
                await db.rollback()
                return {"ok": False, "error": "account_blocked", "message": "Аккаунт заблокирован"}
            if is_frz:
                await db.rollback()
                return {"ok": False, "error": "account_frozen", "message": "Аккаунт заморожен", "reason": frz_reason}

            crow = await (
                await db.execute(
                    "SELECT title, price, is_active FROM cases WHERE id = ?",
                    (int(case_id),),
                )
            ).fetchone()
            if not crow or not int(crow[2]):
                await db.rollback()
                return {"ok": False, "error": "case_not_found", "message": "Кейс не найден или неактивен"}

            case_title, price = crow[0], int(crow[1])
            if bal < price:
                await db.rollback()
                return {"ok": False, "error": "insufficient_balance", "message": "Недостаточно Stars для открытия кейса"}

            rewards = await (
                await db.execute(
                    "SELECT title, reward_type, reward_amount, weight FROM case_rewards WHERE case_id = ? ORDER BY id ASC",
                    (int(case_id),),
                )
            ).fetchall()
            if not rewards:
                await db.rollback()
                return {"ok": False, "error": "case_empty", "message": "В кейсе нет наград"}

            weights = [max(1, int(r[3])) for r in rewards]
            total_w = sum(weights)
            roll = secrets.randbelow(total_w)
            acc = 0
            picked = rewards[-1]
            for r in rewards:
                acc += max(1, int(r[3]))
                if roll < acc:
                    picked = r
                    break

            r_title, r_type, r_amount = picked[0], picked[1], int(picked[2])
            bal_after_pay = bal - price
            await db.execute("UPDATE users SET balance = ? WHERE telegram_id = ?", (bal_after_pay, telegram_id))
            await db.execute(
                """
                INSERT INTO transactions (telegram_id, amount, operation, description, operation_key, created_at)
                VALUES (?, ?, 'case_open', ?, ?, ?)
                """,
                (telegram_id, -price, f"Открытие кейса: {case_title}", spend_key, now_iso),
            )

            final_bal = bal_after_pay
            if r_type == "stars" and r_amount > 0:
                final_bal = bal_after_pay + r_amount
                await db.execute("UPDATE users SET balance = ? WHERE telegram_id = ?", (final_bal, telegram_id))
                await db.execute(
                    """
                    INSERT INTO transactions (telegram_id, amount, operation, description, operation_key, created_at)
                    VALUES (?, ?, 'case_reward', ?, ?, ?)
                    """,
                    (telegram_id, r_amount, f"Награда из кейса ({case_title}): {r_title}", reward_key, now_iso),
                )

            ocur = await db.execute(
                """
                INSERT INTO case_openings
                (telegram_id, case_id, reward_title, reward_amount, price_paid, operation_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (telegram_id, int(case_id), r_title, r_amount, price, spend_key, now_iso),
            )
            opening_id = int(ocur.lastrowid)
            await db.commit()

            return {
                "ok": True,
                "opening_id": opening_id,
                "case_id": int(case_id),
                "case_title": case_title,
                "price_paid": price,
                "reward": {
                    "title": r_title,
                    "type": r_type,
                    "amount": r_amount,
                },
                "balance": final_bal,
                "level": compute_user_level(final_bal),
                "created_at": now_iso,
            }
        except Exception:
            await db.rollback()
            raise


async def list_user_case_openings(telegram_id: int, limit: int = 30) -> list[dict]:
    """Возвращает историю открытий кейсов только указанного Telegram-пользователя."""
    safe_limit = max(1, min(100, int(limit)))
    async with aiosqlite.connect(DB_PATH) as db:
        rows = await (
            await db.execute(
                """
                SELECT o.id, c.title, o.reward_title, o.reward_amount,
                       o.price_paid, o.created_at
                FROM case_openings AS o
                LEFT JOIN cases AS c ON c.id = o.case_id
                WHERE o.telegram_id = ?
                ORDER BY o.id DESC
                LIMIT ?
                """,
                (int(telegram_id), safe_limit),
            )
        ).fetchall()

    return [
        {
            "id": int(row[0]),
            "case_title": row[1] or "Кейс",
            "prize": row[2],
            "reward_amount": int(row[3] or 0),
            "price_paid": int(row[4] or 0),
            "created_at": row[5],
        }
        for row in rows
    ]


async def get_leaderboard(user_id: int, limit: int = 15) -> dict:
    lim = max(1, min(50, int(limit)))
    async with aiosqlite.connect(DB_PATH) as db:
        rows = await (
            await db.execute(
                """
                SELECT telegram_id, username, first_name, balance
                FROM users
                WHERE COALESCE(is_blocked, 0) = 0
                ORDER BY balance DESC, created_at ASC
                """
            )
        ).fetchall()

    top_items = []
    my_rank = None
    my_entry = None
    for idx, (uid, uname, fname, bal) in enumerate(rows, start=1):
        bal_i = int(bal or 0)
        lvl = compute_user_level(bal_i)
        entry = {
            "rank": idx,
            "telegram_id": int(uid),
            "username": uname or "",
            "first_name": fname or "Пользователь",
            "balance": bal_i,
            "level": lvl["level"],
            "is_top3": idx <= 3,
        }
        if int(uid) == int(user_id):
            my_rank = idx
            my_entry = entry
        if idx <= lim:
            top_items.append(entry)

    return {
        "ok": True,
        "leaderboard": top_items,
        "user_rank": my_rank,
        "user_entry": my_entry,
    }
