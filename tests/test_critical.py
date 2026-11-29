"""
Критические тесты MOROZWAY:
- регистрация и однократная реферальная награда
- защита от самореферала
- блокировка / разблокировка и проверка в get_user_active
- сохранение скриншотов/хэшей, однократная проверка заявки, причина отклонения и уведомления
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEST_DB = Path(tempfile.gettempdir()) / "morozway_test_freestars.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ.setdefault("BOT_TOKEN", "0000000000:TESTTOKEN_FOR_UNITTESTS_ONLY")
os.environ.setdefault("ADMIN_ID", "1")

import bot.database as database
import bot.extended_db as extended_db

database.DB_PATH = str(TEST_DB)
extended_db.DB_PATH = str(TEST_DB)
extended_db.SUBMISSIONS_DIR = TEST_DB.parent / "morozway_test_submissions"


class TestCritical(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if TEST_DB.exists():
            TEST_DB.unlink()
        await database.init_db()
        await extended_db.init_extra_db()

    async def asyncTearDown(self):
        if TEST_DB.exists():
            TEST_DB.unlink()
        if extended_db.SUBMISSIONS_DIR.exists():
            for p in sorted(extended_db.SUBMISSIONS_DIR.rglob("*"), reverse=True):
                if p.is_file():
                    p.unlink()
                elif p.is_dir():
                    p.rmdir()
            extended_db.SUBMISSIONS_DIR.rmdir()

    async def test_register_and_referral_once(self):
        r1 = await database.register_user(100, "ref_user", "Referrer")
        self.assertTrue(r1["is_new"])
        code = r1["referral_code"]

        r2 = await database.register_user(200, "newbie", "Newbie", referral_code=code)
        self.assertTrue(r2["is_new"])

        ok = await database.activate_user(200)
        self.assertTrue(ok)

        stats = await database.get_user_stats(100)
        self.assertIsNotNone(stats)
        self.assertEqual(stats["referral_count"], 1)
        self.assertEqual(stats["balance"], database.REFERRAL_REWARD)
        self.assertEqual(stats["referral_earned"], database.REFERRAL_REWARD)

        ok2 = await database.activate_user(200)
        self.assertFalse(ok2)
        stats2 = await database.get_user_stats(100)
        self.assertEqual(stats2["balance"], database.REFERRAL_REWARD)

    async def test_self_referral_blocked(self):
        r1 = await database.register_user(300, "self", "Self")
        code = r1["referral_code"]
        r2 = await database.register_user(300, "self", "Self", referral_code=code)
        self.assertFalse(r2["is_new"])
        stats = await database.get_user_stats(300)
        self.assertEqual(stats["balance"], 0)

    async def test_block_unblock(self):
        await database.register_user(400, "blocked", "Blocked")
        self.assertFalse(await database.is_user_blocked(400))

        ok = await database.block_user(400)
        self.assertTrue(ok)
        self.assertTrue(await database.is_user_blocked(400))

        await database.activate_user(400)
        self.assertFalse(await extended_db.get_user_active(400))

        ok2 = await database.unblock_user(400)
        self.assertTrue(ok2)
        self.assertFalse(await database.is_user_blocked(400))
        self.assertTrue(await extended_db.get_user_active(400))

    async def test_block_nonexistent(self):
        self.assertFalse(await database.block_user(999999))
        self.assertFalse(await database.unblock_user(999999))
        self.assertFalse(await database.is_user_blocked(999999))

    async def test_submission_files_review_and_notify_once(self):
        await database.register_user(500, "tasker", "Tasker")
        await database.activate_user(500)

        task_id = await extended_db.create_task(
            "Test task", "desc", "comment", 5, 2
        )
        sid = await extended_db.create_submission(
            500,
            task_id,
            comment_text="Сделано в 3 каналах",
            screenshots=[
                ("shot1.jpg", b"\xff\xd8\xff\xe0proof1"),
                ("shot2.png", b"\x89PNG\r\n\x1a\nproof2"),
            ],
        )
        self.assertIsNotNone(sid)
        self.assertIsNone(await extended_db.create_submission(500, task_id))

        details = await extended_db.get_submission_details(sid)
        self.assertEqual(details["screenshots_count"], 2)
        self.assertEqual(len(details["files"]), 2)
        self.assertEqual(details["comment_text"], "Сделано в 3 каналах")
        self.assertTrue(Path(details["files"][0]["file_path"]).exists())

        status = await extended_db.review_submission(sid, admin_id=1, approve=True)
        self.assertEqual(status, "approved")

        stats = await database.get_user_stats(500)
        self.assertEqual(stats["balance"], 5)

        status2 = await extended_db.review_submission(sid, admin_id=1, approve=True)
        self.assertEqual(status2, "already_reviewed")
        stats2 = await database.get_user_stats(500)
        self.assertEqual(stats2["balance"], 5)

        bot = AsyncMock()
        sent1 = await extended_db.notify_submission_review(bot, sid)
        self.assertTrue(sent1)
        self.assertEqual(bot.send_message.call_count, 1)

        sent2 = await extended_db.notify_submission_review(bot, sid)
        self.assertFalse(sent2)
        self.assertEqual(bot.send_message.call_count, 1)

    async def test_reject_with_reason(self):
        await database.register_user(501, "tasker2", "Tasker2")
        await database.activate_user(501)
        task_id = await extended_db.create_task("Task2", "desc", "cmt", 3, 1)
        sid = await extended_db.create_submission(
            501, task_id, screenshots=[("one.jpg", b"\xff\xd8\xff\xe0one")]
        )
        res = await extended_db.review_submission(
            sid, admin_id=1, approve=False, rejection_reason="Не виден никнейм"
        )
        self.assertEqual(res, "rejected")
        details = await extended_db.get_submission_details(sid)
        self.assertEqual(details["rejection_reason"], "Не виден никнейм")

    async def test_migration_is_blocked_column(self):
        import aiosqlite
        async with aiosqlite.connect(database.DB_PATH) as db:
            cur = await db.execute("PRAGMA table_info(users)")
            cols = {row[1] for row in await cur.fetchall()}
            self.assertIn("is_blocked", cols)


if __name__ == "__main__":
    unittest.main()
