"""
Критические тесты MOROZWAY:
- регистрация и однократная реферальная награда
- защита от самореферала
- блокировка / разблокировка и проверка в get_user_active
- сохранение скриншотов/хэшей, однократная проверка заявки, причина отклонения и уведомления
"""
import ast
import json
import aiosqlite
import os
import sys
import tempfile
import unittest
from enum import Enum
from pathlib import Path
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace
from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEST_DB = Path(tempfile.gettempdir()) / "morozway_test_freestars.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ.setdefault("BOT_TOKEN", "0000000000:TESTTOKEN_FOR_UNITTESTS_ONLY")
os.environ.setdefault("ADMIN_ID", "1")

import bot.database as database
import bot.extended_db as extended_db
import bot.api as api
import bot.admin_panel as admin_panel
import bot.main as main
from bot.tasks_admin import parse_task
from bot.subscriptions import chat_member_status_value, is_chat_member

database.DB_PATH = str(TEST_DB)
extended_db.DB_PATH = str(TEST_DB)
extended_db.SUBMISSIONS_DIR = TEST_DB.parent / "morozway_test_submissions"


class TestCritical(unittest.IsolatedAsyncioTestCase):
    def test_aiogram_string_enum_chat_member_status_is_normalized(self):
        class Status(str, Enum):
            MEMBER = "member"
            LEFT = "left"
            ADMINISTRATOR = "administrator"

        self.assertEqual(chat_member_status_value(Status.MEMBER), "member")
        self.assertEqual(chat_member_status_value(SimpleNamespace(status=Status.ADMINISTRATOR)), "administrator")
        self.assertTrue(is_chat_member(SimpleNamespace(status=Status.MEMBER)))
        self.assertTrue(is_chat_member(SimpleNamespace(status=Status.ADMINISTRATOR)))
        self.assertFalse(is_chat_member(SimpleNamespace(status=Status.LEFT)))

    async def test_basic_api_auth_rejects_frozen_user_before_captcha(self):
        request = SimpleNamespace(
            headers={"X-Telegram-Init-Data": "signed-test-data"},
            app={},
        )
        with (
            patch("bot.api.verify_init_data", return_value={"id": 321}),
            patch("bot.api.is_user_blocked", new=AsyncMock(return_value=False)),
            patch("bot.api.is_user_frozen", new=AsyncMock(return_value=True)),
        ):
            with self.assertRaises(web.HTTPForbidden):
                await api._auth_basic_user(request)

    async def test_startup_preflight_checks_bot_polling_and_required_chat_admin(self):
        bot_instance = SimpleNamespace(
            get_me=AsyncMock(return_value=SimpleNamespace(id=777)),
            get_webhook_info=AsyncMock(return_value=SimpleNamespace(url="")),
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status="administrator")),
        )
        with (
            patch("bot.api.get_required_chats", new=AsyncMock(return_value=[(-100123, "Required", "https://t.me/example", "channel")])),
            patch("bot.api.get_app_setting", new=AsyncMock(return_value="0")),
        ):
            result = await api.startup_preflight(bot_instance)
        self.assertTrue(result["telegram_api_ok"])
        self.assertTrue(result["polling_ready"])
        self.assertTrue(result["required_chats_ok"])
        self.assertEqual(result["required_chat_count"], 1)
        self.assertTrue(result["required_chats_configured"])
        self.assertTrue(result["admin_configured"])
        self.assertTrue(result["maintenance_off"])
        self.assertTrue(result["ready"])

    async def test_startup_preflight_rejects_empty_required_subscription_list(self):
        bot_instance = SimpleNamespace(
            get_me=AsyncMock(return_value=SimpleNamespace(id=777)),
            get_webhook_info=AsyncMock(return_value=SimpleNamespace(url="")),
            get_chat_member=AsyncMock(),
        )
        with (
            patch("bot.api.get_required_chats", new=AsyncMock(return_value=[])),
            patch("bot.api.get_app_setting", new=AsyncMock(return_value="0")),
        ):
            result = await api.startup_preflight(bot_instance)
        self.assertEqual(result["required_chat_count"], 0)
        self.assertFalse(result["required_chats_configured"])
        self.assertFalse(result["required_chats_ok"])
        self.assertFalse(result["ready"])
        bot_instance.get_chat_member.assert_not_awaited()

    async def test_subscription_checks_normalize_enum_membership_statuses(self):
        class Status(str, Enum):
            MEMBER = "member"
            LEFT = "left"

        bot_instance = SimpleNamespace(
            get_chat_member=AsyncMock(side_effect=[
                SimpleNamespace(status=Status.MEMBER),
                SimpleNamespace(status=Status.LEFT),
            ])
        )
        with (
            patch("bot.subscriptions.get_required_chats", new=AsyncMock(return_value=[
                (-1001, "Joined", "https://t.me/joined", "channel"),
                (-1002, "Left", "https://t.me/left", "channel"),
            ])),
            patch("bot.subscriptions.revoke_referral_reward", new=AsyncMock()) as revoke,
        ):
            missing = await __import__("bot.subscriptions", fromlist=["check_user_subscriptions"]).check_user_subscriptions(bot_instance, 123)
        self.assertEqual(missing, [("Left", "https://t.me/left")])
        revoke.assert_awaited_once()

    async def test_authenticated_api_rejects_user_missing_required_subscription(self):
        bot_instance = object()
        request = SimpleNamespace(
            headers={"X-Telegram-Init-Data": "signed-test-data"},
            app={"bot": bot_instance},
        )
        with (
            patch("bot.api.verify_init_data", return_value={"id": 123}),
            patch("bot.api.is_user_blocked", new=AsyncMock(return_value=False)),
            patch("bot.api.get_user_active", new=AsyncMock(return_value=True)),
            patch("bot.api.get_required_chats", new=AsyncMock(return_value=[(-100123, "Required", "https://t.me/example", "channel")])),
            patch("bot.api.check_user_subscriptions", new=AsyncMock(return_value=[("Required", "https://t.me/example")] )) as check_subs,
            patch("bot.api.get_app_setting", new=AsyncMock(return_value="0")),
        ):
            with self.assertRaises(web.HTTPForbidden):
                await api.authenticated_user(request)
        check_subs.assert_awaited_once_with(bot_instance, 123)

    async def test_authenticated_api_fails_closed_when_no_required_channels_exist(self):
        request = SimpleNamespace(
            headers={"X-Telegram-Init-Data": "signed-test-data"},
            app={"bot": object()},
        )
        with (
            patch("bot.api.verify_init_data", return_value={"id": 321}),
            patch("bot.api.is_user_blocked", new=AsyncMock(return_value=False)),
            patch("bot.api.get_user_active", new=AsyncMock(return_value=True)),
            patch("bot.api.get_required_chats", new=AsyncMock(return_value=[])),
            patch("bot.api.check_user_subscriptions", new=AsyncMock()) as check_subs,
        ):
            with self.assertRaises(web.HTTPServiceUnavailable):
                await api.authenticated_user(request)
        check_subs.assert_not_awaited()

    async def test_captcha_new_fails_closed_when_channels_are_not_configured(self):
        request = SimpleNamespace(headers={}, app={"bot": object()})
        with (
            patch("bot.api._auth_basic_user", new=AsyncMock(return_value={"id": 322})),
            patch("bot.api.get_required_chats", new=AsyncMock(return_value=[])),
            patch("bot.api.check_user_subscriptions", new=AsyncMock()) as check_subs,
        ):
            response = await api.captcha_new(request)
        self.assertEqual(response.status, 503)
        self.assertEqual(json.loads(response.text), {
            "ok": False,
            "error": "required_subscriptions_not_configured",
            "message": "Владелец ещё не настроил обязательные каналы.",
        })
        check_subs.assert_not_awaited()

    def test_admin_text_handlers_are_scoped_to_pending_admin_actions(self):
        for relative_path, function_name, state_name in (
            ("bot/admin_panel.py", "handle_custom_reject_reason", "pending_reject_custom"),
            ("bot/tasks_admin.py", "receive_task_data", "waiting"),
        ):
            source = (ROOT / relative_path).read_text(encoding="utf-8")
            module = ast.parse(source)
            handler = next(
                node for node in module.body
                if isinstance(node, ast.AsyncFunctionDef) and node.name == function_name
            )
            decorator_source = "\n".join(ast.unparse(item) for item in handler.decorator_list)
            self.assertIn(state_name, decorator_source)
            self.assertIn("from_user", decorator_source)
            self.assertIn("id", decorator_source)

    def test_main_admin_guard_is_defined_and_checks_telegram_user(self):
        source = (ROOT / "bot" / "main.py").read_text(encoding="utf-8")
        module = ast.parse(source)
        helper = next(
            (node for node in module.body
             if isinstance(node, ast.FunctionDef) and node.name == "is_admin"),
            None,
        )
        self.assertIsNotNone(helper, "main.py uses is_admin but must define it")
        loaded_names = {
            node.id for node in ast.walk(helper)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        }
        self.assertIn("ADMIN_ID", loaded_names)
        self.assertTrue(any(
            isinstance(node, ast.Constant) and node.value == "from_user"
            for node in ast.walk(helper)
        ))
        self.assertTrue(any(
            isinstance(node, ast.Attribute) and node.attr == "id"
            for node in ast.walk(helper)
        ))

    def test_profile_and_referral_links_share_the_same_validation(self):
        api_source = (ROOT / "app" / "static" / "api.js").read_text(encoding="utf-8")
        self.assertIn('profileReferralLink.textContent = referralUrlValid ? referralUrl', api_source)
        self.assertIn('referralLink.textContent = referralUrlValid ? referralUrl', api_source)
        self.assertNotIn('referralLink.textContent = data.referral_link', api_source)

    def test_frontend_has_no_demo_referral_or_placeholder_task_flow(self):
        script = (ROOT / "app" / "static" / "script.js").read_text(encoding="utf-8")
        api = (ROOT / "app" / "static" / "api.js").read_text(encoding="utf-8")
        self.assertNotIn("refdemo", script)
        self.assertNotIn("Здесь будет текст комментария", script)
        self.assertIn('window.commentTaskConfig = null', script)
        self.assertIn('Сначала выбери активное задание из списка.', script)
        self.assertIn('Ссылка временно недоступна', api)
        self.assertIn('button.disabled = !referralUrlValid', api)
        self.assertIn('Раздел не запущен', script)
        self.assertNotIn('buildRouletteStrip', api)
        self.assertNotIn('renderRouletteItems', api)
        self.assertNotIn('spinCase', api)
        self.assertNotIn('caseHistory', script)
        self.assertIn('id="morozwayTaskList"', script)

    def test_frontend_resets_private_state_when_telegram_account_changes(self):
        source = (ROOT / "app" / "static" / "api.js").read_text(encoding="utf-8")
        self.assertIn("window.MOROZWAY_RESET_ACCOUNT_STATE = resetAccountState", source)
        self.assertIn("lastData = null", source)
        self.assertIn("casesCache = []", source)
        self.assertIn('"withdrawHistoryList"', source)
        self.assertIn('referralLink: "—"', source)
        self.assertIn('"withdrawCustom"', source)
        self.assertIn('"morozwayReferralLeaderboard"', source)
        self.assertIn("MOROZWAY_CLEAR_VERIFIED_USER", source)

    def test_mini_app_url_points_to_published_app_directory(self):
        source = (ROOT / "bot" / "main.py").read_text(encoding="utf-8")
        module = ast.parse(source)
        assignment = next(
            node for node in module.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "MINI_APP_URL"
                    for target in node.targets)
        )
        self.assertEqual(
            ast.literal_eval(assignment.value),
            "https://moroz-code.github.io/morozway-mini-app/app/",
        )

    def test_preflight_does_not_shadow_is_admin_helper(self):
        source = (ROOT / "bot" / "main.py").read_text(encoding="utf-8")
        module = ast.parse(source)
        handler = next(
            node for node in module.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "preflight_cmd"
        )
        local_assignments = {
            node.id for node in ast.walk(handler)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
        }
        self.assertNotIn("is_admin", local_assignments)
        self.assertTrue(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "is_admin"
            for node in ast.walk(handler)
        ))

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

    async def test_user_stats_include_real_days_in_bot_and_filter_blocked_referrals(self):
        owner = await database.register_user(810, "owner", "Owner")
        invited = await database.register_user(811, "invited", "Invited", referral_code=owner["referral_code"])
        await database.activate_user(811)
        stats = await database.get_user_stats(810)
        self.assertEqual(stats["referral_count"], 1)
        self.assertGreaterEqual(stats["days_in_bot"], 1)
        await database.block_user(811)
        stats_after_block = await database.get_user_stats(810)
        self.assertEqual(stats_after_block["referral_count"], 0)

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

    async def test_captcha_reuses_active_challenge_and_enforces_attempt_limit(self):
        await database.register_user(709, "captcha_user", "CAPTCHA User")
        first = await database.create_captcha_challenge(709)
        second = await database.create_captcha_challenge(709)
        self.assertEqual(first["token"], second["token"])

        wrong = "999"
        result1 = await database.verify_captcha_challenge(709, first["token"], wrong)
        self.assertEqual(result1["error"], "wrong_answer")
        self.assertEqual(result1["attempts_left"], 2)
        result2 = await database.verify_captcha_challenge(709, first["token"], wrong)
        self.assertEqual(result2["error"], "wrong_answer")
        result3 = await database.verify_captcha_challenge(709, first["token"], wrong)
        self.assertEqual(result3["error"], "max_attempts_exceeded")

        next_challenge = await database.create_captcha_challenge(709)
        self.assertNotEqual(first["token"], next_challenge["token"])

    async def test_captcha_activation_grants_referral_once(self):
        referrer = await database.register_user(710, "referrer", "Referrer")
        await database.register_user(
            711, "captcha_invitee", "CAPTCHA Invitee",
            referral_code=referrer["referral_code"],
        )
        challenge = await database.create_captcha_challenge(711)

        # The answer is intentionally not returned by the public challenge API.
        # Recover it only inside this isolated unit test from the stored hash.
        candidates = [str(n) for n in range(0, 32)]
        stored_hash = await self._captcha_hash(challenge["token"])
        correct = next(
            value for value in candidates
            if database._hash_captcha_answer(challenge["token"], value) == stored_hash
        )

        result = await database.verify_captcha_challenge(
            711, challenge["token"], correct
        )
        self.assertTrue(result["ok"])
        self.assertTrue(await extended_db.get_user_active(711))
        self.assertTrue(await database.has_captcha_passed(711))

        stats = await database.get_user_stats(710)
        self.assertEqual(stats["balance"], database.REFERRAL_REWARD)
        self.assertEqual(stats["referral_earned"], database.REFERRAL_REWARD)

        repeated = await database.verify_captcha_challenge(
            711, challenge["token"], correct
        )
        self.assertFalse(repeated["ok"])
        stats_after = await database.get_user_stats(710)
        self.assertEqual(stats_after["balance"], database.REFERRAL_REWARD)

    async def _captcha_hash(self, token):
        import aiosqlite
        async with aiosqlite.connect(database.DB_PATH) as db:
            row = await (await db.execute(
                "SELECT answer_hash FROM captcha_challenges WHERE token = ?",
                (token,),
            )).fetchone()
        return row[0]

    async def test_referral_reward_is_revoked_once_after_unsubscribe(self):
        referrer = await database.register_user(720, "referrer", "Referrer")
        await database.register_user(
            721, "invitee", "Invitee",
            referral_code=referrer["referral_code"],
        )
        self.assertTrue(await database.activate_user(721))
        before = await database.get_user_stats(720)
        self.assertEqual(before["balance"], database.REFERRAL_REWARD)

        result = await database.revoke_referral_reward(721, "Тестовая отписка")
        self.assertTrue(result["ok"])
        self.assertEqual(result["amount"], database.REFERRAL_REWARD)
        after = await database.get_user_stats(720)
        self.assertEqual(after["balance"], 0)
        self.assertEqual(after["referral_count"], 0)
        self.assertEqual(after["referral_earned"], 0)

        repeated = await database.revoke_referral_reward(721, "Повтор")
        self.assertFalse(repeated["ok"])
        self.assertEqual(repeated["error"], "already_reversed")
        after_repeat = await database.get_user_stats(720)
        self.assertEqual(after_repeat["balance"], 0)

    async def test_direct_subscription_task_rewards_once_and_updates_task_status(self):
        await database.register_user(850, "subscriber", "Subscriber")
        await database.activate_user(850)
        task_id = await extended_db.create_task(
            "Подписка на канал", "Подпишись на канал", "", 4, 1,
            task_type="subscribe", target_chat_id=-1001234567890,
            target_url="https://t.me/example_channel",
        )
        first = await extended_db.complete_direct_task(850, task_id, "subscribe")
        self.assertTrue(first["ok"])
        self.assertFalse(first["duplicate"])
        self.assertEqual(first["reward"], 4)
        self.assertEqual(first["balance"], 4)

        duplicate = await extended_db.complete_direct_task(850, task_id, "subscribe")
        self.assertTrue(duplicate["ok"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["balance"], 4)

        tasks = await extended_db.get_tasks_for_user(850)
        task = next(item for item in tasks if item["id"] == task_id)
        self.assertEqual(task["task_type"], "subscribe")
        self.assertEqual(task["target_chat_id"], -1001234567890)
        self.assertEqual(task["user_status"], "completed")

    async def test_subscription_task_api_verifies_membership_before_reward(self):
        await database.register_user(853, "api_subscriber", "API Subscriber")
        await database.activate_user(853)
        task_id = await extended_db.create_task(
            "Подписка API", "Подпишись", "", 6, 1,
            task_type="subscribe", target_chat_id=-1001234567890,
            target_url="https://t.me/example_channel",
        )
        bot_instance = SimpleNamespace(
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status="member"))
        )
        request = SimpleNamespace(
            match_info={"task_id": str(task_id)},
            app={"bot": bot_instance},
        )
        with (
            patch("bot.api.authenticated_user", new=AsyncMock(return_value={"id": 853})),
            patch("bot.api.is_user_frozen", new=AsyncMock(return_value=False)),
            patch("bot.api.is_chat_member", return_value=True),
        ):
            response = await api.task_complete_handler(request)
        self.assertEqual(response.status, 200)
        result = json.loads(response.text)
        self.assertEqual(result["reward"], 6)
        self.assertEqual((await database.get_user_stats(853))["balance"], 6)

    async def test_subscription_task_api_does_not_reward_non_member(self):
        await database.register_user(854, "nonmember", "Non Member")
        await database.activate_user(854)
        task_id = await extended_db.create_task(
            "Подписка API 2", "Подпишись", "", 6, 1,
            task_type="subscribe", target_chat_id=-1001234567891,
            target_url="https://t.me/example_channel_2",
        )
        bot_instance = SimpleNamespace(
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status="left"))
        )
        request = SimpleNamespace(
            match_info={"task_id": str(task_id)},
            app={"bot": bot_instance},
        )
        with (
            patch("bot.api.authenticated_user", new=AsyncMock(return_value={"id": 854})),
            patch("bot.api.is_user_frozen", new=AsyncMock(return_value=False)),
            patch("bot.api.is_chat_member", return_value=False),
        ):
            response = await api.task_complete_handler(request)
        self.assertEqual(response.status, 409)
        self.assertEqual((await database.get_user_stats(854))["balance"], 0)

    async def test_pending_photo_sessions_reserve_global_task_slots_atomically(self):
        await database.register_user(861, "photo_first", "Photo First")
        await database.register_user(862, "photo_second", "Photo Second")
        await database.activate_user(861)
        await database.activate_user(862)
        task_id = await extended_db.create_task(
            "Proof reservation", "Send one photo", "", 4, 1,
            task_type="proof",
        )
        async with aiosqlite.connect(TEST_DB) as db:
            await db.execute("UPDATE tasks SET max_completions=1 WHERE id=?", (task_id,))
            await db.commit()

        first = await extended_db.create_pending_task_submission(
            861, task_id, "ignored", 0, 1
        )
        second = await extended_db.create_pending_task_submission(
            862, task_id, "ignored", 0, 1
        )
        self.assertTrue(first)
        self.assertFalse(second)

        second_tasks = await extended_db.get_tasks_for_user(862)
        second_task = next(item for item in second_tasks if item["id"] == task_id)
        self.assertEqual(second_task["user_status"], "limit_reached")

        first_session = await extended_db.get_pending_task_submission(861)
        sid = await extended_db.create_submission(
            861, task_id, screenshots=[("proof.jpg", b"first-proof")],
            allow_pending_photo_session=True,
        )
        self.assertIsNotNone(sid)
        self.assertIsNotNone(first_session)
        await extended_db.clear_pending_task_submission(861)

    async def test_legacy_submission_cannot_bypass_pending_photo_session(self):
        await database.register_user(863, "photo_locked", "Photo Locked")
        await database.activate_user(863)
        task_id = await extended_db.create_task(
            "Proof lock", "Send one photo", "", 4, 1,
            task_type="proof",
        )
        self.assertTrue(await extended_db.create_pending_task_submission(
            863, task_id, "ignored", 0, 1
        ))
        with self.assertRaisesRegex(ValueError, "active photo submission session"):
            await extended_db.create_submission(
                863, task_id, screenshots=[("proof.jpg", b"legacy-proof")]
            )

    async def test_direct_task_global_limit_is_atomic(self):
        await database.register_user(851, "first", "First")
        await database.register_user(852, "second", "Second")
        await database.activate_user(851)
        await database.activate_user(852)
        task_id = await extended_db.create_task(
            "Open bot", "Открой бота", "", 3, 1, task_type="open_bot"
        )
        async with aiosqlite.connect(TEST_DB) as db:
            await db.execute("UPDATE tasks SET max_completions=1 WHERE id=?", (task_id,))
            await db.commit()
        first = await extended_db.complete_direct_task(851, task_id, "open_bot")
        second = await extended_db.complete_direct_task(852, task_id, "open_bot")
        self.assertTrue(first["ok"])
        self.assertEqual(second["error"], "limit_reached")
        self.assertEqual((await database.get_user_stats(851))["balance"], 3)
        self.assertEqual((await database.get_user_stats(852))["balance"], 0)

    def test_subscription_task_requires_a_specific_channel_link(self):
        with self.assertRaises(ValueError):
            parse_task(
                "Название: Bad\nОписание: Bad\nТип: subscribe\nНаграда: 2\n"
                "ID чата: -100123\nСсылка: https://t.me/"
            )

    def test_admin_task_parser_supports_verified_task_types(self):
        subscribe = parse_task(
            "Название: Подписка\nОписание: Подпишись\nТип: subscribe\n"
            "Награда: 5\nID чата: -1001234567890\nСсылка: https://t.me/example_channel"
        )
        self.assertEqual(subscribe[5], "subscribe")
        self.assertEqual(subscribe[6], -1001234567890)
        self.assertEqual(subscribe[7], "https://t.me/example_channel")
        open_bot = parse_task(
            "Название: Открой бота\nОписание: Нажми Start\nТип: open_bot\nНаграда: 2"
        )
        self.assertEqual(open_bot[5], "open_bot")
        with self.assertRaises(ValueError):
            parse_task(
                "Название: Bad\nОписание: Bad\nТип: subscribe\nНаграда: 2\n"
                "ID чата: -100123\nСсылка: https://example.com"
            )

    async def test_duplicate_screenshot_is_rejected_and_reported(self):
        await database.register_user(730, "first", "First")
        await database.register_user(731, "second", "Second")
        await database.activate_user(730)
        await database.activate_user(731)
        task_id = await extended_db.create_task(
            "Screenshot task", "desc", "comment", 2, 1
        )
        proof = b"\\xff\\xd8\\xff\\xe0identical-proof"
        first = await extended_db.create_submission(
            730, task_id, screenshots=[("proof.jpg", proof)]
        )
        self.assertIsNotNone(first)

        with self.assertRaisesRegex(ValueError, "повторный скриншот"):
            await extended_db.create_submission(
                731, task_id, screenshots=[("copy.jpg", proof)]
            )

        import aiosqlite
        async with aiosqlite.connect(database.DB_PATH) as db:
            row = await (await db.execute(
                "SELECT category, telegram_id, related_user_id FROM fraud_reports ORDER BY id DESC LIMIT 1"
            )).fetchone()
        self.assertEqual(row, ("duplicate_screenshot", 731, 730))

    async def test_referral_tree_contains_descendants(self):
        root = await database.register_user(740, "root", "Root")
        child = await database.register_user(
            741, "child", "Child", referral_code=root["referral_code"]
        )
        await database.register_user(
            742, "grandchild", "Grandchild", referral_code=child["referral_code"]
        )
        tree = await database.get_referral_tree(740, max_depth=3)
        self.assertEqual([item["telegram_id"] for item in tree], [740, 741, 742])
        self.assertEqual([item["depth"] for item in tree], [0, 1, 2])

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

    async def test_pending_photo_session_persists_and_clears(self):
        await database.register_user(450, "photo_user", "Photo User")
        await database.activate_user(450)
        task_id = await extended_db.create_task("Persistent task", "desc", "comment", 4, 2)

        created = await extended_db.create_pending_task_submission(
            450, task_id, "Persistent task", 4, 2, "proof comment"
        )
        self.assertTrue(created)
        self.assertFalse(await extended_db.create_pending_task_submission(
            450, task_id, "Duplicate", 4, 2
        ))
        locked_tasks = await extended_db.get_tasks_for_user(450)
        locked_task = next(item for item in locked_tasks if item["id"] == task_id)
        self.assertEqual(locked_task["user_status"], "pending_other")

        progress1 = await extended_db.add_pending_task_submission_photo(
            450, "first.jpg", b"\\xff\\xd8\\xff\\xe0first"
        )
        self.assertEqual(progress1, (1, 2))

        # Re-read from SQLite after the write, as a fresh bot process would.
        restored = await extended_db.get_pending_task_submission(450)
        self.assertEqual(restored["task_title"], "Persistent task")
        self.assertEqual(restored["comment"], "proof comment")
        self.assertEqual(len(restored["images"]), 1)
        self.assertEqual(restored["images"][0][1], b"\\xff\\xd8\\xff\\xe0first")

        progress2 = await extended_db.add_pending_task_submission_photo(
            450, "second.jpg", b"\\xff\\xd8\\xff\\xe0second"
        )
        self.assertEqual(progress2, (2, 2))
        restored = await extended_db.get_pending_task_submission(450)
        self.assertEqual(len(restored["images"]), 2)
        self.assertTrue(await extended_db.clear_pending_task_submission(450))
        self.assertIsNone(await extended_db.get_pending_task_submission(450))
        self.assertFalse(await extended_db.clear_pending_task_submission(450))

    async def test_screenshot_submission_rejects_direct_task_types(self):
        task_id = await extended_db.create_task(
            "Подписка", "Подпишись", "", 3, 0,
            task_type="subscribe", target_chat_id=-100123, target_url="https://t.me/example"
        )
        with self.assertRaisesRegex(ValueError, "does not accept screenshot"):
            await extended_db.create_submission(
                703, task_id, screenshots=[("proof.jpg", b"\\xff\\xd8\\xff\\xe0proof")]
            )

    async def test_direct_task_cannot_complete_while_photo_session_is_pending(self):
        await database.register_user(704, "direct", "Direct")
        await database.activate_user(704)
        task_id = await extended_db.create_task(
            "Открыть бота", "Открой", "", 3, 0, task_type="open_bot"
        )
        proof_task_id = await extended_db.create_task(
            "Фотоотчёт", "Отправь фото", "", 1, 1, task_type="proof"
        )
        self.assertTrue(await extended_db.create_pending_task_submission(
            704, proof_task_id, "Фотоотчёт", 1, 1
        ))
        result = await extended_db.complete_direct_task(704, task_id, "open_bot")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "pending_submission")

    async def test_other_tasks_are_locked_while_user_has_pending_review(self):
        first_task = await extended_db.create_task("Первое", "", "", 2, 1)
        second_task = await extended_db.create_task("Второе", "", "", 2, 1)
        sid = await extended_db.create_submission(701, first_task, screenshots=[])
        self.assertIsNotNone(sid)
        tasks = await extended_db.get_tasks_for_user(701)
        by_id = {task["id"]: task for task in tasks}
        self.assertEqual(by_id[first_task]["user_status"], "pending")
        self.assertEqual(by_id[second_task]["user_status"], "pending_other")

    async def test_pending_photo_session_cannot_start_during_review(self):
        task_id = await extended_db.create_task("Ожидает проверки", "", "", 2, 1)
        sid = await extended_db.create_submission(702, task_id, screenshots=[])
        self.assertIsNotNone(sid)
        created = await extended_db.create_pending_task_submission(
            702, task_id, "Ожидает проверки", 2, 1
        )
        self.assertFalse(created)
        self.assertTrue(await extended_db.has_pending_submission(702))

    async def test_global_task_limit_reserves_slots_for_pending_submissions(self):
        task_id = await extended_db.create_task(
            "Ограниченное задание", "Описание", "Инструкция", 2, 1
        )
        async with aiosqlite.connect(TEST_DB) as db:
            await db.execute(
                "UPDATE tasks SET max_completions=1 WHERE id=?",
                (task_id,),
            )
            await db.commit()

        first = await extended_db.create_submission(501, task_id, screenshots=[])
        self.assertIsNotNone(first)

        with self.assertRaisesRegex(ValueError, "Global task limit reached"):
            await extended_db.create_submission(502, task_id, screenshots=[])

        second_user_tasks = await extended_db.get_tasks_for_user(502)
        limited = next(task for task in second_user_tasks if task["id"] == task_id)
        self.assertEqual(limited["user_status"], "limit_reached")
        self.assertEqual(limited["approved_count"], 0)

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


    async def test_admin_configured_referral_reward_applies_once(self):
        referrer = await database.register_user(700, "referrer", "Referrer")
        await database.register_user(
            701, "invitee", "Invitee", referral_code=referrer["referral_code"]
        )
        await database.set_app_setting("referral_reward", "7")

        self.assertTrue(await database.activate_user(701))
        stats = await database.get_user_stats(700)
        self.assertEqual(stats["balance"], 7)
        self.assertEqual(stats["referral_earned"], 7)

        self.assertFalse(await database.activate_user(701))
        stats_after = await database.get_user_stats(700)
        self.assertEqual(stats_after["balance"], 7)

    async def test_referral_leaderboard_uses_real_activated_invites(self):
        ref_a = await database.register_user(810, "ref_a", "Ref A")
        ref_b = await database.register_user(811, "ref_b", "Ref B")
        await database.register_user(
            812, "invite_a1", "Invite A1", referral_code=ref_a["referral_code"]
        )
        await database.register_user(
            813, "invite_a2", "Invite A2", referral_code=ref_a["referral_code"]
        )
        await database.register_user(
            814, "invite_b1", "Invite B1", referral_code=ref_b["referral_code"]
        )

        await database.activate_user(812)
        await database.activate_user(813)
        await database.activate_user(814)

        board = await database.get_referral_leaderboard(810, limit=15)
        self.assertEqual(board["leaderboard"][0]["telegram_id"], 810)
        self.assertEqual(board["leaderboard"][0]["referral_count"], 2)
        self.assertEqual(board["user_rank"], 1)

        reversed_reward = await database.revoke_referral_reward(813, "Тест отписки")
        self.assertTrue(reversed_reward["ok"])

        board_after = await database.get_referral_leaderboard(810, limit=15)
        row_a = next(item for item in board_after["leaderboard"] if item["telegram_id"] == 810)
        self.assertEqual(row_a["referral_count"], 1)
        self.assertEqual(board_after["total"], 2)


    async def _create_funded_user(self, telegram_id):
        await database.register_user(telegram_id, "withdraw_user", "Withdraw User")
        import aiosqlite
        async with aiosqlite.connect(database.DB_PATH) as db:
            await db.execute(
                "UPDATE users SET balance = 100 WHERE telegram_id = ?",
                (telegram_id,),
            )
            await db.commit()

    async def test_withdrawal_rejection_refunds_once(self):
        await self._create_funded_user(600)

        created = await database.create_withdrawal_request(
            600, 25, "stars", "@recipient", min_amount=10
        )
        self.assertTrue(created["ok"])
        self.assertEqual(created["balance"], 75)

        rejected = await database.review_withdrawal_request(
            created["withdrawal_id"], admin_id=1, action="reject",
            comment="Проверка возврата",
        )
        self.assertTrue(rejected["ok"])
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["balance"], 100)

        repeated = await database.review_withdrawal_request(
            created["withdrawal_id"], admin_id=1, action="reject"
        )
        self.assertFalse(repeated["ok"])
        self.assertEqual(repeated["error"], "already_reviewed")

        stats = await database.get_user_stats(600)
        self.assertEqual(stats["balance"], 100)

    async def test_paid_withdrawal_is_not_refunded(self):
        await self._create_funded_user(601)

        created = await database.create_withdrawal_request(
            601, 40, "stars", "@recipient", min_amount=10
        )
        self.assertTrue(created["ok"])
        self.assertEqual(created["balance"], 60)

        paid = await database.review_withdrawal_request(
            created["withdrawal_id"], admin_id=1, action="paid"
        )
        self.assertTrue(paid["ok"])
        self.assertEqual(paid["status"], "paid")
        self.assertEqual(paid["balance"], 60)

        repeated = await database.review_withdrawal_request(
            created["withdrawal_id"], admin_id=1, action="paid"
        )
        self.assertFalse(repeated["ok"])
        self.assertEqual(repeated["error"], "already_reviewed")

        stats = await database.get_user_stats(601)
        self.assertEqual(stats["balance"], 60)

    async def test_withdrawal_request_is_idempotent_for_same_request_id(self):
        await self._create_funded_user(604)

        first = await database.create_withdrawal_request(
            604, 20, "stars", "@recipient", min_amount=10,
            request_id="stable-request-identifier-604",
        )
        second = await database.create_withdrawal_request(
            604, 20, "stars", "@recipient", min_amount=10,
            request_id="stable-request-identifier-604",
        )

        self.assertTrue(first["ok"])
        self.assertTrue(second["ok"])
        self.assertFalse(first.get("duplicate"))
        self.assertTrue(second.get("duplicate"))
        self.assertEqual(first["withdrawal_id"], second["withdrawal_id"])
        self.assertEqual((await database.get_user_stats(604))["balance"], 80)
        async with aiosqlite.connect(TEST_DB) as db:
            count = await (await db.execute(
                "SELECT COUNT(*) FROM withdrawals WHERE telegram_id=604"
            )).fetchone()
        self.assertEqual(int(count[0]), 1)

    async def test_withdrawal_request_id_conflict_rejects_different_payload(self):
        await self._create_funded_user(605)

        first = await database.create_withdrawal_request(
            605, 20, "stars", "@recipient", min_amount=10,
            request_id="stable-request-identifier-605",
        )
        conflict = await database.create_withdrawal_request(
            605, 25, "stars", "@recipient", min_amount=10,
            request_id="stable-request-identifier-605",
        )

        self.assertTrue(first["ok"])
        self.assertFalse(conflict["ok"])
        self.assertEqual(conflict["error"], "idempotency_conflict")
        self.assertEqual((await database.get_user_stats(605))["balance"], 80)

    async def test_withdrawal_rejects_invalid_telegram_recipient(self):
        await self._create_funded_user(603)
        invalid = await database.create_withdrawal_request(
            603, 20, "stars", "not a Telegram account", min_amount=10
        )
        self.assertFalse(invalid["ok"])
        self.assertEqual(invalid["error"], "invalid_destination")
        stats = await database.get_user_stats(603)
        self.assertEqual(stats["balance"], 100)

    async def test_withdrawal_rejects_below_minimum_and_insufficient_balance(self):
        await self._create_funded_user(602)

        below_minimum = await database.create_withdrawal_request(
            602, 5, "stars", "@recipient", min_amount=10
        )
        self.assertFalse(below_minimum["ok"])
        self.assertEqual(below_minimum["error"], "below_minimum")

        insufficient = await database.create_withdrawal_request(
            602, 150, "stars", "@recipient", min_amount=10
        )
        self.assertFalse(insufficient["ok"])
        self.assertEqual(insufficient["error"], "insufficient_balance")

        stats = await database.get_user_stats(602)
        self.assertEqual(stats["balance"], 100)


    async def test_open_bot_deep_link_completes_only_after_all_gates(self):
        await database.register_user(855, "openbot", "Open Bot")
        await database.activate_user(855)
        task_id = await extended_db.create_task(
            "Открыть MOROZWAY", "Нажми Start", "", 5, 0, task_type="open_bot"
        )
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=855, username="openbot", first_name="Open Bot"),
            chat=SimpleNamespace(id=855),
            answer=AsyncMock(),
        )
        command = SimpleNamespace(args=f"task_{task_id}")
        with (
            patch("bot.main.is_user_blocked", new=AsyncMock(return_value=False)),
            patch("bot.main.is_user_frozen", new=AsyncMock(return_value=False)),
            patch("bot.main.get_app_setting", new=AsyncMock(return_value="0")),
            patch("bot.main.join_channel_ready", new=AsyncMock(return_value=True)),
            patch("bot.main.check_user_subscriptions", new=AsyncMock(return_value=[])),
            patch("bot.main.show_access", new=AsyncMock()),
        ):
            await main.start(message, command)
        self.assertEqual((await database.get_user_stats(855))["balance"], 5)
        message.answer.assert_awaited_once()
        self.assertIn("Начислено: +5", message.answer.await_args.args[0])

    async def test_open_bot_deep_link_does_not_reward_during_maintenance(self):
        await database.register_user(856, "openbot2", "Open Bot 2")
        await database.activate_user(856)
        task_id = await extended_db.create_task(
            "Открыть MOROZWAY 2", "Нажми Start", "", 5, 0, task_type="open_bot"
        )
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=856, username="openbot2", first_name="Open Bot 2"),
            chat=SimpleNamespace(id=856),
            answer=AsyncMock(),
        )
        command = SimpleNamespace(args=f"task_{task_id}")
        with (
            patch("bot.main.is_user_blocked", new=AsyncMock(return_value=False)),
            patch("bot.main.is_user_frozen", new=AsyncMock(return_value=False)),
            patch("bot.main.get_app_setting", new=AsyncMock(return_value="1")),
            patch("bot.main.join_channel_ready", new=AsyncMock(return_value=True)),
            patch("bot.main.check_user_subscriptions", new=AsyncMock(return_value=[])),
            patch("bot.main.show_access", new=AsyncMock()),
        ):
            await main.start(message, command)
        self.assertEqual((await database.get_user_stats(856))["balance"], 0)
        message.answer.assert_not_awaited()
    async def test_admin_system_panel_uses_live_service_status(self):
        query = SimpleNamespace(
            from_user=SimpleNamespace(id=1),
            bot=SimpleNamespace(),
            message=SimpleNamespace(edit_text=AsyncMock()),
            answer=AsyncMock(),
        )
        with (
            patch("bot.admin_panel.is_admin_id", return_value=True),
            patch("bot.admin_panel.get_app_setting", new=AsyncMock(return_value="0")),
            patch("bot.admin_panel.get_live_system_status", new=AsyncMock(
                return_value=("работает · HTTP 200", "подключён", "активен", "проверены · 1", "ГОТОВ")
            )),
        ):
            await admin_panel.cb_sys(query)
        rendered = query.message.edit_text.await_args.args[0]
        self.assertIn("API Mini App: <b>работает · HTTP 200</b>", rendered)
        self.assertIn("Telegram Bot API: <b>подключён</b>", rendered)
        self.assertIn("Получение обновлений: <b>активен</b>", rendered)
        self.assertIn("Обязательные каналы: <b>проверены · 1</b>", rendered)
        self.assertIn("Готовность к запуску: <b>ГОТОВ</b>", rendered)
        self.assertNotIn("API Mini App: <b>активен</b>", rendered)

    async def test_admin_callback_handlers_answer_callback_only_once(self):
        query = SimpleNamespace(
            from_user=SimpleNamespace(id=1),
            data="adm:toggle_maint",
            message=SimpleNamespace(edit_text=AsyncMock()),
            answer=AsyncMock(),
        )
        with (
            patch("bot.admin_panel.is_admin_id", return_value=True),
            patch("bot.admin_panel.get_app_setting", new=AsyncMock(return_value="0")),
            patch("bot.admin_panel.set_app_setting", new=AsyncMock()),
            patch("bot.admin_panel.cb_sys", new=AsyncMock()) as render_system,
        ):
            await admin_panel.cb_toggle_maint(query)
        query.answer.assert_awaited_once()
        render_system.assert_awaited_once_with(query, answer=False)

        query.data = "adm:ctog:-1001234567890"
        query.answer.reset_mock()
        with (
            patch("bot.admin_panel.is_admin_id", return_value=True),
            patch("bot.admin_panel.get_all_required_chats", new=AsyncMock(return_value=[(-1001234567890, "Channel", "https://t.me/channel", "channel", 1)])),
            patch("bot.admin_panel.set_chat_active", new=AsyncMock()),
            patch("bot.admin_panel.cb_chans", new=AsyncMock()) as render_channels,
        ):
            await admin_panel.cb_ctog(query)
        query.answer.assert_awaited_once_with("Статус изменён")
        render_channels.assert_awaited_once_with(query, answer=False)

        query.data = "adm:cdel:-1001234567890"
        query.answer.reset_mock()
        with (
            patch("bot.admin_panel.is_admin_id", return_value=True),
            patch("bot.admin_panel.remove_required_chat", new=AsyncMock()),
            patch("bot.admin_panel.cb_chans", new=AsyncMock()) as render_channels,
        ):
            await admin_panel.cb_cdel(query)
        query.answer.assert_awaited_once_with("Канал удалён")
        render_channels.assert_awaited_once_with(query, answer=False)


if __name__ == "__main__":
    unittest.main()
