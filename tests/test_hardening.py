import os, sys, tempfile, unittest
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOT_TOKEN", "0000000000:TESTTOKEN_FOR_UNITTESTS_ONLY")
os.environ.setdefault("ADMIN_ID", "1")
import bot.database as database
import bot.extended_db as extended_db
import bot.hardening as h

DB = Path(tempfile.gettempdir()) / "morozway_hardening_test.db"


class Hardening(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if DB.exists():
            DB.unlink()
        for m in (database, extended_db, h):
            m.DB_PATH = str(DB)
        await database.init_db()
        await extended_db.init_extra_db()
        await h.init_hardening()
        await database.register_user(10, "a", "A")
        await database.register_user(20, "b", "B")

    async def test_ledger_is_immutable_and_balance_matches(self):
        r = await database.apply_balance_operation(10, 5, "bonus", "t", "k1")
        self.assertTrue(r["ok"])
        import aiosqlite
        async with aiosqlite.connect(DB) as db:
            with self.assertRaises(Exception):
                await db.execute("UPDATE transactions SET amount=999")
            with self.assertRaises(Exception):
                await db.execute("DELETE FROM transactions")
        self.assertEqual(await h.balance_mismatches(), [])
        # дубль операции не меняет баланс
        r2 = await database.apply_balance_operation(10, 5, "bonus", "t", "k1")
        self.assertTrue(r2["duplicate"])
        self.assertEqual(r2["balance"], 5)

    async def test_negative_balance_rejected(self):
        r = await database.apply_balance_operation(20, -1, "x", "t", "neg1")
        self.assertFalse(r["ok"])

    async def test_support_ticket_replies_go_to_ticket_owner(self):
        t1 = await h.create_ticket(10, "help a")
        t2 = await h.create_ticket(20, "help b")
        self.assertNotEqual(t1, t2)
        self.assertEqual((await h.get_ticket(t1))["telegram_id"], 10)
        self.assertEqual((await h.get_ticket(t2))["telegram_id"], 20)
        self.assertEqual(await h.create_ticket(10, "more"), t1)  # дописывается в открытое
        await h.add_admin_reply(t1, "ok", False)
        hist = await h.ticket_history(t1)
        self.assertEqual([m["sender"] for m in hist], ["user", "user", "admin"])
        self.assertFalse(hist[-1]["delivered"])
        self.assertTrue(await h.close_ticket(t1))
        self.assertFalse(await h.close_ticket(t1))
        self.assertEqual(await h.ticket_history(t2), [h_ for h_ in await h.ticket_history(t2)])
        self.assertEqual(len(await h.ticket_history(t2)), 1)

    async def test_user_card_and_isolated_history(self):
        await database.apply_balance_operation(10, 7, "bonus", "t", "k10")
        c = await h.user_card(10)
        self.assertEqual(c["balance"], 7)
        self.assertEqual((await h.user_card(20))["balance"], 0)
        self.assertEqual(len(await h.user_history(20)), 0)
        self.assertIsNone(await h.user_card(999))
        self.assertEqual(await h.activity_score(10), 0)

    async def test_rate_limit(self):
        async def ok(_):
            return web.Response(text="ok")
        h._hits.clear()
        codes = []
        for _ in range(h.RATE_LIMIT + 3):
            req = make_mocked_request("GET", "/api/me", headers={"X-Telegram-Init-Data": "abc"})
            codes.append((await h.rate_limit_middleware(req, ok)).status)
        self.assertEqual(codes[:h.RATE_LIMIT], [200] * h.RATE_LIMIT)
        self.assertEqual(codes[-1], 429)
        # другой пользователь не затронут
        req = make_mocked_request("GET", "/api/me", headers={"X-Telegram-Init-Data": "other"})
        self.assertEqual((await h.rate_limit_middleware(req, ok)).status, 200)


if __name__ == "__main__":
    unittest.main()
