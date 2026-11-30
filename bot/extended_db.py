import hashlib
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import aiosqlite

from bot.database import DB_PATH

SUBMISSIONS_DIR = Path(DB_PATH).resolve().parent / "submissions"


def _safe_filename(name: str, index: int) -> str:
    base = os.path.basename(name or f"proof_{index + 1}.jpg")
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return cleaned[:80] or f"proof_{index + 1}.jpg"


def _validate_task_config(task_type, target_chat_id=None, target_url=None):
    task_type = str(task_type or "proof").strip().lower()
    if task_type not in ("proof", "subscribe", "open_bot"):
        raise ValueError("Unsupported task type")
    if task_type == "subscribe":
        try:
            chat_id = int(target_chat_id)
        except (TypeError, ValueError):
            raise ValueError("Subscription task requires a Telegram chat ID")
        from urllib.parse import urlparse
        parsed = urlparse(str(target_url or "").strip())
        if (
            chat_id >= 0
            or parsed.scheme != "https"
            or parsed.hostname not in ("t.me", "telegram.me")
            or not parsed.path.strip("/")
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Subscription task requires a negative chat ID and Telegram HTTPS URL")
        return task_type, chat_id, str(target_url).strip()
    return task_type, None, None


async def init_extra_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS task_submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                reviewed_by INTEGER,
                task_id INTEGER,
                task_reward INTEGER,
                task_title TEXT,
                comment_text TEXT,
                rejection_reason TEXT,
                notified_at TEXT,
                screenshots_count INTEGER NOT NULL DEFAULT 0
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                comment_text TEXT NOT NULL DEFAULT '',
                reward INTEGER NOT NULL DEFAULT 2,
                required_screenshots INTEGER NOT NULL DEFAULT 10,
                max_completions INTEGER NOT NULL DEFAULT 0,
                per_user_limit INTEGER NOT NULL DEFAULT 1,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        tcols = await (await db.execute("PRAGMA table_info(tasks)")).fetchall()
        tcol_names = [c[1] for c in tcols]
        if "max_completions" not in tcol_names:
            await db.execute("ALTER TABLE tasks ADD COLUMN max_completions INTEGER NOT NULL DEFAULT 0")
        if "per_user_limit" not in tcol_names:
            await db.execute("ALTER TABLE tasks ADD COLUMN per_user_limit INTEGER NOT NULL DEFAULT 1")
        for name, definition in (
            ("task_type", "TEXT NOT NULL DEFAULT 'proof'"),
            ("target_chat_id", "INTEGER"),
            ("target_url", "TEXT"),
        ):
            if name not in tcol_names:
                await db.execute(f"ALTER TABLE tasks ADD COLUMN {name} {definition}")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS task_completions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                telegram_id INTEGER NOT NULL,
                completed_at TEXT NOT NULL,
                UNIQUE(task_id, telegram_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS submission_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id INTEGER NOT NULL,
                telegram_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                sha256_hash TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (submission_id) REFERENCES task_submissions(id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS submission_image_hashes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sha256_hash TEXT NOT NULL,
                submission_id INTEGER NOT NULL,
                telegram_id INTEGER NOT NULL,
                task_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY (submission_id) REFERENCES task_submissions(id)
            )
        """)

        cur = await db.execute("PRAGMA table_info(task_submissions)")
        columns = {row[1] for row in await cur.fetchall()}

        migrations = (
            ("task_id", "INTEGER"),
            ("task_reward", "INTEGER"),
            ("task_title", "TEXT"),
            ("comment_text", "TEXT"),
            ("rejection_reason", "TEXT"),
            ("notified_at", "TEXT"),
            ("screenshots_count", "INTEGER NOT NULL DEFAULT 0"),
        )
        for name, definition in migrations:
            if name not in columns:
                await db.execute(
                    f"ALTER TABLE task_submissions ADD COLUMN {name} {definition}"
                )

        sf_cols = {row[1] for row in await (await db.execute("PRAGMA table_info(submission_files)")).fetchall()}
        for name, definition in (
            ("submission_id", "INTEGER NOT NULL DEFAULT 0"),
            ("telegram_id", "INTEGER NOT NULL DEFAULT 0"),
            ("filename", "TEXT NOT NULL DEFAULT ''"),
            ("file_path", "TEXT NOT NULL DEFAULT ''"),
            ("sha256_hash", "TEXT NOT NULL DEFAULT ''"),
            ("file_size", "INTEGER NOT NULL DEFAULT 0"),
            ("created_at", "TEXT NOT NULL DEFAULT ''"),
        ):
            if name not in sf_cols:
                await db.execute(f"ALTER TABLE submission_files ADD COLUMN {name} {definition}")

        sih_cols = {row[1] for row in await (await db.execute("PRAGMA table_info(submission_image_hashes)")).fetchall()}
        for name, definition in (
            ("sha256_hash", "TEXT NOT NULL DEFAULT ''"),
            ("submission_id", "INTEGER NOT NULL DEFAULT 0"),
            ("telegram_id", "INTEGER NOT NULL DEFAULT 0"),
            ("task_id", "INTEGER"),
            ("created_at", "TEXT NOT NULL DEFAULT ''"),
        ):
            if name not in sih_cols:
                await db.execute(f"ALTER TABLE submission_image_hashes ADD COLUMN {name} {definition}")
        if "image_hash" in sih_cols:
            await db.execute("UPDATE submission_image_hashes SET sha256_hash = COALESCE(image_hash, '') WHERE sha256_hash = ''")
        elif "file_hash" in sih_cols:
            await db.execute("UPDATE submission_image_hashes SET sha256_hash = COALESCE(file_hash, '') WHERE sha256_hash = ''")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS pending_task_submissions (
                telegram_id INTEGER PRIMARY KEY,
                task_id INTEGER NOT NULL,
                task_title TEXT NOT NULL,
                task_reward INTEGER NOT NULL,
                required INTEGER NOT NULL,
                comment_text TEXT,
                created_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_pending_task_submissions_task
            ON pending_task_submissions(task_id)
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS pending_task_submission_photos (
                telegram_id INTEGER NOT NULL,
                photo_index INTEGER NOT NULL,
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (telegram_id, photo_index),
                FOREIGN KEY (telegram_id) REFERENCES pending_task_submissions(telegram_id)
                    ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_submissions_status
            ON task_submissions(status)
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_submission_files_sid
            ON submission_files(submission_id)
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_submission_hashes_hash
            ON submission_image_hashes(sha256_hash)
        """)
        await db.commit()


async def get_user_active(user_id):
    """Пользователь активен только если активирован и не заблокирован."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT is_activated, COALESCE(is_blocked, 0) FROM users WHERE telegram_id=?",
            (user_id,)
        )
        row = await cur.fetchone()
        if not row:
            return False
        is_activated, is_blocked = row
        return bool(is_activated) and not bool(is_blocked)


async def create_submission(user_id, task_id=None, comment_text=None, screenshots=None, allow_pending_photo_session=False):
    """Создаёт заявку на проверку и при наличии сохраняет скриншоты и их хэши."""
    screenshots = list(screenshots or [])
    cleaned_comment = (comment_text or "").strip() or None
    now = datetime.now(timezone.utc).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")

        # Reject exact screenshot reuse from an existing pending/approved submission.
        # Rejected and failed submissions remain retryable after the user fixes the proof.
        digests = [hashlib.sha256(payload).hexdigest() for _name, payload in screenshots]
        duplicate_digest = next(
            (digest for digest in digests if digests.count(digest) > 1),
            None,
        )
        duplicate_owner = None
        duplicate_sid = None
        if duplicate_digest is None:
            for digest in digests:
                existing_hash = await (
                    await db.execute(
                        """
                        SELECT h.telegram_id, h.submission_id
                        FROM submission_image_hashes h
                        JOIN task_submissions s ON s.id = h.submission_id
                        WHERE h.sha256_hash = ?
                          AND s.status IN ('pending', 'approved')
                        LIMIT 1
                        """,
                        (digest,),
                    )
                ).fetchone()
                if existing_hash:
                    duplicate_digest = digest
                    duplicate_owner = int(existing_hash[0])
                    duplicate_sid = int(existing_hash[1])
                    break

        if duplicate_digest is not None:
            report_details = (
                f"Повторный SHA-256 скриншота {duplicate_digest}; "
                f"предыдущая заявка #{duplicate_sid if duplicate_sid is not None else 'в этой же отправке'}."
            )
            await db.execute(
                """
                INSERT INTO fraud_reports
                (telegram_id, related_user_id, category, severity, details, status, created_at)
                VALUES (?, ?, 'duplicate_screenshot', 'high', ?, 'open', ?)
                """,
                (user_id, duplicate_owner, report_details, now),
            )
            await db.commit()
            raise ValueError(
                "Обнаружен повторный скриншот. Заявка не отправлена; случай передан администратору."
            )

        cur = await db.execute(
            "SELECT id FROM task_submissions WHERE telegram_id=? AND status='pending' LIMIT 1",
            (user_id,)
        )
        if await cur.fetchone():
            await db.rollback()
            return None

        pending_photo = await (
            await db.execute(
                "SELECT task_id FROM pending_task_submissions WHERE telegram_id=? LIMIT 1",
                (int(user_id),),
            )
        ).fetchone()
        if pending_photo and not (
            allow_pending_photo_session and int(pending_photo[0]) == int(task_id or 0)
        ):
            await db.rollback()
            raise ValueError("You already have an active photo submission session")

        task_reward = None
        task_title = None
        if task_id is not None:
            cur = await db.execute(
                "SELECT title, reward, is_active, COALESCE(task_type, 'proof') FROM tasks WHERE id=?",
                (task_id,)
            )
            task = await cur.fetchone()
            if not task or not task[2]:
                await db.rollback()
                return None
            if str(task[3] or "proof") != "proof":
                await db.rollback()
                raise ValueError("This task does not accept screenshot submissions")
            task_title, task_reward = task[0], task[1]

        if task_id is not None:
            tcur = await db.execute(
                """
                SELECT is_active, COALESCE(max_completions, 0), COALESCE(per_user_limit, 1)
                FROM tasks WHERE id=?
                """,
                (task_id,),
            )
            trow = await tcur.fetchone()
            if not trow:
                await db.rollback()
                raise ValueError("Task not found")
            t_active, max_comp, per_u_lim = int(trow[0]), int(trow[1]), int(trow[2])
            if not t_active:
                await db.rollback()
                raise ValueError("Task is inactive")
            if per_u_lim > 0:
                ucur = await db.execute(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM task_submissions
                         WHERE telegram_id=? AND task_id=? AND status IN ('pending', 'approved')) +
                        (SELECT COUNT(*) FROM task_completions
                         WHERE telegram_id=? AND task_id=?)
                    """,
                    (user_id, task_id, user_id, task_id),
                )
                ucnt = int((await ucur.fetchone())[0])
                if ucnt >= per_u_lim:
                    await db.rollback()
                    raise ValueError("User task limit reached")
            if max_comp > 0:
                gcur = await db.execute(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM task_submissions
                         WHERE task_id=? AND status IN ('pending', 'approved')) +
                        (SELECT COUNT(*) FROM task_completions WHERE task_id=?) +
                        (SELECT COUNT(*) FROM pending_task_submissions
                         WHERE task_id=? AND telegram_id<>?)
                    """,
                    (task_id, task_id, task_id, int(user_id)),
                )
                gcnt = int((await gcur.fetchone())[0])
                if gcnt >= max_comp:
                    await db.rollback()
                    raise ValueError("Global task limit reached")

        cur = await db.execute("""
            INSERT INTO task_submissions
                (telegram_id, status, created_at, task_id, task_reward, task_title, comment_text, screenshots_count)
            VALUES (?, 'pending', ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            now,
            task_id,
            task_reward,
            task_title,
            cleaned_comment,
            len(screenshots),
        ))
        sid = cur.lastrowid

        if screenshots:
            sub_dir = SUBMISSIONS_DIR / str(sid)
            sub_dir.mkdir(parents=True, exist_ok=True)
            for idx, (orig_name, payload) in enumerate(screenshots):
                digest = hashlib.sha256(payload).hexdigest()
                safe_name = _safe_filename(orig_name, idx)
                file_path = sub_dir / f"{idx + 1}_{digest[:12]}_{safe_name}"
                file_path.write_bytes(payload)

                await db.execute("""
                    INSERT INTO submission_files
                        (submission_id, telegram_id, filename, file_path, sha256_hash, file_size, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    sid,
                    user_id,
                    safe_name,
                    str(file_path),
                    digest,
                    len(payload),
                    now,
                ))
                await db.execute("""
                    INSERT INTO submission_image_hashes
                        (sha256_hash, submission_id, telegram_id, task_id, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    digest,
                    sid,
                    user_id,
                    task_id,
                    now,
                ))

        await db.commit()
        return sid


async def mark_submission_failed(sid):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE task_submissions SET status='delivery_failed' WHERE id=? AND status='pending'",
            (sid,)
        )
        await db.commit()


async def get_pending_submissions(limit=10):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            SELECT id, telegram_id, created_at
            FROM task_submissions
            WHERE status='pending'
            ORDER BY id ASC LIMIT ?
        """, (limit,))
        return await cur.fetchall()


async def get_submission_details(sid: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            SELECT id, telegram_id, status, created_at, reviewed_at, reviewed_by,
                   task_id, task_reward, task_title, comment_text, rejection_reason,
                   notified_at, screenshots_count
            FROM task_submissions
            WHERE id=?
        """, (sid,))
        row = await cur.fetchone()
        if not row:
            return None

        fcur = await db.execute("""
            SELECT id, filename, file_path, sha256_hash, file_size, created_at
            FROM submission_files
            WHERE submission_id=?
            ORDER BY id ASC
        """, (sid,))
        files = await fcur.fetchall()

        return {
            "id": row[0],
            "telegram_id": row[1],
            "status": row[2],
            "created_at": row[3],
            "reviewed_at": row[4],
            "reviewed_by": row[5],
            "task_id": row[6],
            "task_reward": row[7],
            "task_title": row[8],
            "comment_text": row[9],
            "rejection_reason": row[10],
            "notified_at": row[11],
            "screenshots_count": row[12],
            "files": [
                {
                    "id": f[0],
                    "filename": f[1],
                    "file_path": f[2],
                    "sha256_hash": f[3],
                    "file_size": f[4],
                    "created_at": f[5],
                }
                for f in files
            ],
        }


async def review_submission(sid, admin_id, approve, rejection_reason=None):
    reason = None
    if not approve and rejection_reason:
        reason = str(rejection_reason).strip()[:500] or None

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys=ON")
        await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute(
            "SELECT telegram_id, status, task_reward, task_title FROM task_submissions WHERE id=?",
            (sid,)
        )
        row = await cur.fetchone()
        if not row:
            await db.rollback()
            return "not_found"

        user_id, status, saved_reward, saved_title = row
        if status != "pending":
            await db.rollback()
            return "already_reviewed"

        new_status = "approved" if approve else "rejected"
        await db.execute("""
            UPDATE task_submissions
            SET status=?, reviewed_at=?, reviewed_by=?, rejection_reason=?
            WHERE id=? AND status='pending'
        """, (new_status, datetime.now(timezone.utc).isoformat(), admin_id, reason, sid))

        if approve:
            if saved_reward is not None:
                reward = max(0, min(1000, int(saved_reward)))
            else:
                cur = await db.execute(
                    "SELECT value FROM app_settings WHERE key='comment_reward'"
                )
                setting = await cur.fetchone()
                try:
                    reward = max(0, min(1000, int(setting[0]))) if setting else 2
                except (ValueError, TypeError):
                    reward = 2

            description = (
                f"Награда за задание: {saved_title}"
                if saved_title else "Награда за проверенное задание"
            )

            cur = await db.execute("""
                INSERT OR IGNORE INTO transactions
                (telegram_id, amount, operation, description, operation_key, created_at)
                VALUES (?, ?, 'task', ?, ?, ?)
            """, (
                user_id,
                reward,
                description,
                f"task_submission:{sid}",
                datetime.now(timezone.utc).isoformat(),
            ))
            if cur.rowcount == 1:
                await db.execute(
                    "UPDATE users SET balance=balance+? WHERE telegram_id=?",
                    (reward, user_id)
                )

        await db.commit()
        return new_status


async def notify_submission_review(bot, sid: int) -> bool:
    """Отправляет пользователю уведомление о результате проверки заявки один раз."""
    if not bot:
        return False

    details = await get_submission_details(sid)
    if not details or details["notified_at"]:
        return False
    if details["status"] not in ("approved", "rejected"):
        return False

    user_id = details["telegram_id"]
    task_label = details["task_title"] or f"задание #{details['task_id'] or sid}"

    if details["status"] == "approved":
        reward = details["task_reward"] if details["task_reward"] is not None else 0
        text = (
            f"✅ Заявка #{sid} одобрена!\n\n"
            f"Задание: {task_label}\n"
            f"Начислено: +{reward} ⭐"
        )
    else:
        reason_line = (
            f"\nПричина: {details['rejection_reason']}"
            if details["rejection_reason"] else ""
        )
        text = (
            f"❌ Заявка #{sid} отклонена.\n\n"
            f"Задание: {task_label}{reason_line}\n"
            f"Вы можете исправить недочёты и отправить заявку повторно."
        )

    await bot.send_message(user_id, text)

    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE task_submissions SET notified_at=? WHERE id=? AND notified_at IS NULL",
            (now, sid)
        )
        await db.commit()
    return True


async def get_dashboard():
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM users")
        users = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM users WHERE is_activated=1")
        active = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM task_submissions WHERE status='pending'")
        pending = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COALESCE(SUM(balance),0) FROM users")
        balance = (await cur.fetchone())[0]
        return {"users": users, "active": active, "pending": pending, "balance": balance}


async def create_task(
    title, description, comment_text, reward, required_screenshots,
    task_type="proof", target_chat_id=None, target_url=None,
):
    task_type, target_chat_id, target_url = _validate_task_config(task_type, target_chat_id, target_url)
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            INSERT INTO tasks
                (title, description, comment_text, reward, required_screenshots,
                 is_active, created_at, updated_at, task_type, target_chat_id, target_url)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
        """, (
            title, description, comment_text, reward,
            required_screenshots, now, now, task_type, target_chat_id, target_url
        ))
        await db.commit()
        return cur.lastrowid


async def get_tasks(active_only=False):
    async with aiosqlite.connect(DB_PATH) as db:
        sql = """
            SELECT id, title, description, comment_text, reward,
                   required_screenshots, is_active, task_type, target_chat_id, target_url
            FROM tasks
        """
        if active_only:
            sql += " WHERE is_active=1"
        sql += " ORDER BY id DESC"
        cur = await db.execute(sql)
        return await cur.fetchall()


async def get_task(task_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            SELECT id, title, description, comment_text, reward,
                   required_screenshots, is_active, task_type, target_chat_id, target_url
            FROM tasks WHERE id=?
        """, (task_id,))
        return await cur.fetchone()


async def complete_direct_task(user_id: int, task_id: int, expected_type: str) -> dict:
    """Однократно завершает auto-verified subscribe/open_bot task and awards Stars."""
    now = datetime.now(timezone.utc).isoformat()
    user_id = int(user_id)
    task_id = int(task_id)
    expected_type = str(expected_type or "").strip().lower()

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")
        try:
            task = await (
                await db.execute(
                    """SELECT title, reward, is_active, COALESCE(max_completions, 0),
                              COALESCE(per_user_limit, 1), COALESCE(task_type, 'proof')
                       FROM tasks WHERE id=?""",
                    (task_id,),
                )
            ).fetchone()
            if not task or not bool(task[2]):
                await db.rollback()
                return {"ok": False, "error": "task_unavailable"}
            title, reward, _active, max_completions, per_user_limit, task_type = task
            if str(task_type) != expected_type or expected_type not in ("subscribe", "open_bot"):
                await db.rollback()
                return {"ok": False, "error": "wrong_task_type"}

            user = await (
                await db.execute(
                    "SELECT is_activated, COALESCE(is_blocked, 0), COALESCE(is_frozen, 0), balance FROM users WHERE telegram_id=?",
                    (user_id,),
                )
            ).fetchone()
            if not user:
                await db.rollback()
                return {"ok": False, "error": "user_not_found"}
            if not bool(user[0]) or bool(user[1]) or bool(user[2]):
                await db.rollback()
                return {"ok": False, "error": "account_unavailable"}

            pending_review = await (
                await db.execute(
                    "SELECT 1 FROM task_submissions WHERE telegram_id=? AND status='pending' LIMIT 1",
                    (user_id,),
                )
            ).fetchone()
            pending_photo = await (
                await db.execute(
                    "SELECT 1 FROM pending_task_submissions WHERE telegram_id=? LIMIT 1",
                    (user_id,),
                )
            ).fetchone()
            if pending_review or pending_photo:
                await db.rollback()
                return {"ok": False, "error": "pending_submission"}

            existing = await (
                await db.execute(
                    "SELECT id FROM task_completions WHERE task_id=? AND telegram_id=?",
                    (task_id, user_id),
                )
            ).fetchone()
            if existing:
                await db.commit()
                return {"ok": True, "duplicate": True, "task_id": task_id, "reward": 0, "balance": int(user[3])}

            user_used = await (
                await db.execute(
                    """SELECT
                         (SELECT COUNT(*) FROM task_completions WHERE task_id=? AND telegram_id=?) +
                         (SELECT COUNT(*) FROM task_submissions WHERE task_id=? AND telegram_id=? AND status IN ('pending','approved'))""",
                    (task_id, user_id, task_id, user_id),
                )
            ).fetchone()
            if int(per_user_limit or 0) > 0 and int(user_used[0] or 0) >= int(per_user_limit):
                await db.rollback()
                return {"ok": False, "error": "user_limit_reached"}

            global_used = await (
                await db.execute(
                    """SELECT
                         (SELECT COUNT(*) FROM task_completions WHERE task_id=?) +
                         (SELECT COUNT(*) FROM task_submissions WHERE task_id=? AND status IN ('pending','approved'))""",
                    (task_id, task_id),
                )
            ).fetchone()
            if int(max_completions or 0) > 0 and int(global_used[0] or 0) >= int(max_completions):
                await db.rollback()
                return {"ok": False, "error": "limit_reached"}

            await db.execute(
                "INSERT INTO task_completions (task_id, telegram_id, completed_at) VALUES (?, ?, ?)",
                (task_id, user_id, now),
            )
            reward_amount = max(0, min(1000, int(reward or 0)))
            if reward_amount > 0:
                await db.execute(
                    """INSERT INTO transactions
                       (telegram_id, amount, operation, description, operation_key, created_at)
                       VALUES (?, ?, 'task', ?, ?, ?)""",
                    (user_id, reward_amount, f"Награда за задание: {title}", f"task_direct:{task_id}:{user_id}", now),
                )
                await db.execute(
                    "UPDATE users SET balance=balance+? WHERE telegram_id=?",
                    (reward_amount, user_id),
                )
            balance_row = await (
                await db.execute("SELECT balance FROM users WHERE telegram_id=?", (user_id,))
            ).fetchone()
            await db.commit()
            return {"ok": True, "duplicate": False, "task_id": task_id, "reward": reward_amount, "balance": int(balance_row[0])}
        except Exception:
            await db.rollback()
            raise


async def update_task(
    task_id, title, description, comment_text, reward, required_screenshots,
    task_type="proof", target_chat_id=None, target_url=None,
):
    task_type, target_chat_id, target_url = _validate_task_config(task_type, target_chat_id, target_url)
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            UPDATE tasks
            SET title=?, description=?, comment_text=?, reward=?,
                required_screenshots=?, task_type=?, target_chat_id=?, target_url=?, updated_at=?
            WHERE id=?
        """, (
            title, description, comment_text, reward,
            required_screenshots, task_type, target_chat_id, target_url, now, task_id
        ))
        await db.commit()
        return cur.rowcount > 0


async def toggle_task(task_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "UPDATE tasks SET is_active=CASE WHEN is_active=1 THEN 0 ELSE 1 END, updated_at=? WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), task_id)
        )
        await db.commit()
        return cur.rowcount > 0


async def delete_task(task_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        await db.commit()
        return cur.rowcount > 0


async def get_tasks_for_user(user_id: int, active_only: bool = True) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        tcols = await (await db.execute("PRAGMA table_info(tasks)")).fetchall()
        tcol_names = {c[1] for c in tcols}
        has_max = "max_completions" in tcol_names
        has_per = "per_user_limit" in tcol_names
        sel_cols = (
            "id, title, description, comment_text, reward, required_screenshots, is_active, "
            + ("COALESCE(max_completions, 0)" if has_max else "0")
            + ", "
            + ("COALESCE(per_user_limit, 1)" if has_per else "1")
            + ", COALESCE(task_type, 'proof'), target_chat_id, target_url"
        )
        sql = f"SELECT {sel_cols} FROM tasks"
        if active_only:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY id DESC"
        rows = await (await db.execute(sql)).fetchall()

        sub_rows = await (
            await db.execute(
                """
                SELECT task_id, status, rejection_reason, id
                FROM task_submissions
                WHERE telegram_id = ? AND task_id IS NOT NULL
                ORDER BY id DESC
                """,
                (user_id,),
            )
        ).fetchall()

        has_pending_review = any(st == "pending" for _tid, st, _rej, _sid in sub_rows)
        pending_photo_row = await (
            await db.execute(
                "SELECT 1 FROM pending_task_submissions WHERE telegram_id=? LIMIT 1",
                (user_id,),
            )
        ).fetchone()
        has_pending_submission = has_pending_review or pending_photo_row is not None

        app_rows = await (
            await db.execute(
                """
                SELECT task_id,
                       SUM(CASE WHEN status = 'approved' THEN 1 ELSE 0 END),
                       SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END)
                FROM task_submissions
                WHERE task_id IS NOT NULL AND status IN ('pending', 'approved')
                GROUP BY task_id
                """,
            )
        ).fetchall()
        pending_photo_global_rows = await (
            await db.execute(
                "SELECT task_id, COUNT(*) FROM pending_task_submissions GROUP BY task_id"
            )
        ).fetchall()
        user_direct_rows = await (
            await db.execute(
                "SELECT task_id FROM task_completions WHERE telegram_id = ?",
                (user_id,),
            )
        ).fetchall()
        direct_global_rows = await (
            await db.execute(
                "SELECT task_id, COUNT(*) FROM task_completions GROUP BY task_id"
            )
        ).fetchall()

    latest_by_task = {}
    user_used_by_task = {}
    for tid, st, rej, sid in sub_rows:
        tid_int = int(tid)
        if tid_int not in latest_by_task:
            latest_by_task[tid_int] = {"status": st, "rejection_reason": rej, "submission_id": sid}
        if st in ("pending", "approved"):
            user_used_by_task[tid_int] = user_used_by_task.get(tid_int, 0) + 1

    for (tid,) in user_direct_rows:
        tid_int = int(tid)
        user_used_by_task[tid_int] = user_used_by_task.get(tid_int, 0) + 1
        latest_by_task[tid_int] = {"status": "completed", "rejection_reason": None, "submission_id": None}

    approved_global = {int(tid): int(approved or 0) for tid, approved, _pending in app_rows}
    reserved_global = {
        int(tid): int(approved or 0) + int(pending or 0)
        for tid, approved, pending in app_rows
    }
    for tid, count in direct_global_rows:
        tid_int = int(tid)
        approved_global[tid_int] = approved_global.get(tid_int, 0) + int(count or 0)
        reserved_global[tid_int] = reserved_global.get(tid_int, 0) + int(count or 0)
    for tid, count in pending_photo_global_rows:
        tid_int = int(tid)
        reserved_global[tid_int] = reserved_global.get(tid_int, 0) + int(count or 0)

    result = []
    for r in rows:
        tid_int = int(r[0])
        max_comp = int(r[7])
        per_u_lim = int(r[8])
        g_done = approved_global.get(tid_int, 0)
        g_reserved = reserved_global.get(tid_int, 0)
        u_used = user_used_by_task.get(tid_int, 0)
        latest = latest_by_task.get(tid_int)

        if latest and latest["status"] == "pending":
            user_status = "pending"
        elif latest and latest["status"] == "completed":
            user_status = "completed"
        elif has_pending_submission:
            user_status = "pending_other"
        elif per_u_lim > 0 and u_used >= per_u_lim:
            user_status = "completed"
        elif max_comp > 0 and g_reserved >= max_comp:
            user_status = "limit_reached"
        elif latest and latest["status"] == "rejected":
            user_status = "rejected"
        else:
            user_status = "available"

        result.append({
            "id": tid_int,
            "title": r[1],
            "description": r[2],
            "comment": r[3],
            "reward": int(r[4]),
            "required_screenshots": int(r[5]),
            "is_active": bool(r[6]),
            "max_completions": max_comp,
            "per_user_limit": per_u_lim,
            "approved_count": g_done,
            "user_status": user_status,
            "rejection_reason": latest["rejection_reason"] if latest else None,
            "task_type": str(r[9] or "proof"),
            "target_chat_id": r[10],
            "target_url": r[11] or "",
        })
    return result



async def has_pending_submission(user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        row = await (
            await db.execute(
                "SELECT 1 FROM task_submissions WHERE telegram_id=? AND status='pending' LIMIT 1",
                (int(user_id),),
            )
        ).fetchone()
        return row is not None


async def create_pending_task_submission(user_id, task_id, task_title, task_reward, required, comment_text=None):
    """Atomically reserves one global/per-user proof-task slot while photos are collected."""
    user_id = int(user_id)
    task_id = int(task_id)
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")

        task = await (
            await db.execute(
                """SELECT title, reward, required_screenshots, is_active,
                          COALESCE(task_type, 'proof'), COALESCE(max_completions, 0),
                          COALESCE(per_user_limit, 1)
                   FROM tasks WHERE id=?""",
                (task_id,),
            )
        ).fetchone()
        if not task or not bool(task[3]) or str(task[4] or "proof") != "proof":
            await db.rollback()
            return False

        pending_review = await (
            await db.execute(
                "SELECT 1 FROM task_submissions WHERE telegram_id=? AND status='pending' LIMIT 1",
                (user_id,),
            )
        ).fetchone()
        pending_photo = await (
            await db.execute(
                "SELECT 1 FROM pending_task_submissions WHERE telegram_id=? LIMIT 1",
                (user_id,),
            )
        ).fetchone()
        if pending_review or pending_photo:
            await db.rollback()
            return False

        per_user_limit = int(task[6] or 0)
        if per_user_limit > 0:
            user_used = await (
                await db.execute(
                    """SELECT
                         (SELECT COUNT(*) FROM task_submissions
                          WHERE telegram_id=? AND task_id=? AND status IN ('pending','approved')) +
                         (SELECT COUNT(*) FROM task_completions
                          WHERE telegram_id=? AND task_id=?)""",
                    (user_id, task_id, user_id, task_id),
                )
            ).fetchone()
            if int(user_used[0] or 0) >= per_user_limit:
                await db.rollback()
                return False

        max_completions = int(task[5] or 0)
        if max_completions > 0:
            global_used = await (
                await db.execute(
                    """SELECT
                         (SELECT COUNT(*) FROM task_submissions
                          WHERE task_id=? AND status IN ('pending','approved')) +
                         (SELECT COUNT(*) FROM task_completions WHERE task_id=?) +
                         (SELECT COUNT(*) FROM pending_task_submissions WHERE task_id=?)""",
                    (task_id, task_id, task_id),
                )
            ).fetchone()
            if int(global_used[0] or 0) >= max_completions:
                await db.rollback()
                return False

        await db.execute(
            """INSERT INTO pending_task_submissions
               (telegram_id, task_id, task_title, task_reward, required, comment_text, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id, task_id, str(task[0]), int(task[1]), max(1, min(20, int(task[2]))),
                (comment_text or "")[:1500], now,
            ),
        )
        await db.commit()
        return True


async def get_pending_task_submission(user_id):
    """Возвращает сессию и сохранённые фотографии; работает после перезапуска процесса."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            SELECT task_id, task_title, task_reward, required, comment_text
            FROM pending_task_submissions WHERE telegram_id=?
        """, (int(user_id),))
        row = await cur.fetchone()
        if not row:
            return None
        fcur = await db.execute("""
            SELECT filename, file_path FROM pending_task_submission_photos
            WHERE telegram_id=? ORDER BY photo_index
        """, (int(user_id),))
        file_rows = await fcur.fetchall()
    images = []
    for filename, file_path in file_rows:
        path = Path(file_path).resolve()
        root = (SUBMISSIONS_DIR / "_pending" / str(int(user_id))).resolve()
        if root not in path.parents or not path.is_file():
            raise FileNotFoundError("Pending task photo is missing or outside its storage directory")
        images.append((filename, path.read_bytes()))
    return {
        "task_id": row[0],
        "task_title": row[1],
        "task_reward": row[2],
        "required": row[3],
        "comment": row[4] or "",
        "images": images,
    }


async def add_pending_task_submission_photo(user_id, filename, payload):
    """Атомарно добавляет фото в текущую сессию и возвращает (получено, нужно)."""
    user_id = int(user_id)
    if not payload or len(payload) > 5 * 1024 * 1024:
        raise ValueError("Photo must be between 1 byte and 5 MB")
    now = datetime.now(timezone.utc).isoformat()
    safe_name = _safe_filename(filename, 0)
    folder = SUBMISSIONS_DIR / "_pending" / str(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute(
            "SELECT required FROM pending_task_submissions WHERE telegram_id=?",
            (user_id,),
        )
        row = await cur.fetchone()
        if not row:
            await db.rollback()
            return None
        required = int(row[0])
        cur = await db.execute(
            "SELECT COUNT(*) FROM pending_task_submission_photos WHERE telegram_id=?",
            (user_id,),
        )
        count = int((await cur.fetchone())[0])
        if count >= required:
            await db.rollback()
            return count, required
        index = count + 1
        digest = hashlib.sha256(payload).hexdigest()[:12]
        path = folder / f"{index}_{digest}_{safe_name}"
        path.write_bytes(payload)
        try:
            await db.execute("""
                INSERT INTO pending_task_submission_photos
                    (telegram_id, photo_index, filename, file_path, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, index, safe_name, str(path), now))
            await db.commit()
        except Exception:
            await db.rollback()
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return index, required


async def clear_pending_task_submission(user_id):
    """Удаляет сессию и её временные фото; возвращает True, если сессия существовала."""
    user_id = int(user_id)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        cur = await db.execute(
            "SELECT file_path FROM pending_task_submission_photos WHERE telegram_id=?",
            (user_id,),
        )
        paths = [row[0] for row in await cur.fetchall()]
        cur = await db.execute(
            "DELETE FROM pending_task_submissions WHERE telegram_id=?",
            (user_id,),
        )
        await db.commit()
        existed = cur.rowcount > 0
    for raw_path in paths:
        path = Path(raw_path).resolve()
        root = (SUBMISSIONS_DIR / "_pending" / str(user_id)).resolve()
        if root in path.parents:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
    folder = SUBMISSIONS_DIR / "_pending" / str(user_id)
    try:
        folder.rmdir()
    except OSError:
        pass
    return existed
