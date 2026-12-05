from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import COOKIE, create_app
from sessions import Sessions
from storage import Storage


CONTACT = "@demo_padel_test"


class ChatTests(unittest.TestCase):
    def setUp(self):
        data_dir = Path(__file__).resolve().parents[1] / "data"
        work = self.enterContext(TemporaryDirectory(prefix="test-", dir=data_dir))
        self.db = Path(work) / "bot.sqlite3"
        self.app = create_app(self.db)
        self.client = self.enterContext(TestClient(self.app))

    def state(self, client=None):
        response = (client or self.client).get("/api/chat")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def post(self, state, kind, value, *, draft_id=None, client=None):
        return (client or self.client).post(
            "/api/chat",
            headers={"X-Chat-Token": state["token"]},
            json={"kind": kind, "value": value, "revision": state["revision"], "draft_id": draft_id},
        )

    def ok(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def action(self, state, value):
        action = next(item for item in state["actions"] if item["value"] == value)
        return self.ok(self.post(state, "action", value, draft_id=action.get("draft_id")))

    def text(self, state, value):
        return self.ok(self.post(state, "text", value))

    def rows(self, query):
        connection = sqlite3.connect(self.db)
        try:
            return connection.execute(query).fetchall()
        finally:
            connection.close()

    def draft(self, name="Тест Игрок"):
        state = self.action(self.state(), "lead")
        state = self.action(state, "service:0")
        state = self.action(state, "skip")
        state = self.action(state, "skip")
        state = self.text(state, name)
        return self.text(state, CONTACT)

    @staticmethod
    def draft_id(state):
        return next(action["draft_id"] for action in state["actions"] if action["value"] == "confirm")

    def test_home_and_api_with_no_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            with TestClient(create_app(self.db)) as client:
                page = client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn("Первое занятие", page.text)
                self.assertIn("Задайте вопрос о клубе...", page.text)
                self.assertNotIn("page-marker", page.text)
                self.assertIn("Powered by Padel Desk", page.text)
                self.assertIn("Напишите сообщение...", page.text)
                self.assertIn("default-src 'self'", page.headers["Content-Security-Policy"])
                state = self.state(client)
                self.assertFalse(state["expects_text"])
                self.assertEqual(state["messages"], [])
                self.assertEqual(
                    [action["label"] for action in state["actions"] if ":" not in action["value"]],
                    ["Главная", "Услуги", "Частые вопросы", "Оставить заявку", "Обратная связь",
                     "ИИ-консультант"],
                )
                for resource in ("chat.js", "style.css", "fonts/manrope.ttf", "fonts/inter.ttf"):
                    self.assertEqual(client.get(f"/static/{resource}").status_code, 200)

    def test_catalog_matches_spec(self):
        catalog = self.action(self.state(), "services")["catalog"]
        self.assertEqual(len(catalog), 5)
        self.assertEqual(
            [(item["title"], item["price"], item["body"]) for item in catalog],
            [
                ("Аренда корта", "От 6 000 ₽", "60 минут"),
                ("Индивидуальная тренировка", "5 000 ₽ с российским тренером, 8 000 ₽ с испанским тренером",
                 "60 минут, аренда корта оплачивается дополнительно"),
                ("Групповая тренировка", "От 3 500 ₽ с человека",
                 "60 минут, до 4 участников, подбор группы по уровню игры, занятия по расписанию"),
                ("Пробное индивидуальное занятие", "6 000 ₽",
                 "Включены тренер, корт, аренда ракетки и 4 фотографии"),
                ("Клубный турнир", "5 000 ₽ за участника", "2 часа, под руководством тренера"),
            ],
        )

    def test_faq_includes_approved_categories_and_rules(self):
        state = self.action(self.state(), "faq")
        self.assertEqual(
            [action["label"] for action in state["actions"] if action["value"].startswith("faq:")],
            ["Услуги", "Стоимость и оплата", "Тренировки и форматы занятий", "Правила и инфраструктура клуба"],
        )
        for index, terms in enumerate((
            ("корпоративное", "продолжительность", "количество гостей"),
            ("500 ₽", "1 200 ₽", "Полная предоплата", "24 часа"),
            ("российские и европейские тренеры", "российским или испанским тренером"),
            ("07:00 до 00:00", "нескольких минутах от станции метро", "панорамных", "Mondo",
             "15 минут", "чистая спортивная обувь", "своим инвентарём",
             "Абонемент не требуется", "обязательно", "называют его имя", "Кафе", "Коворкинг",
             "правильным питанием", "Разминочная зона", "Сауна", "Студия растяжки"),
        )):
            with self.subTest(category=index):
                state = self.action(state, f"faq:{index}")
                body = " ".join(card["title"] + " " + card["body"] for card in state["answers"])
                for term in terms:
                    self.assertIn(term, body)
                state = self.action(state, "faq")

    def test_unknown_text_and_navigation(self):
        self.assertEqual(self.post(self.state(), "text", "неизвестный ввод").status_code, 409)
        state = self.text(self.action(self.state(), "lead"), "неизвестный ввод")
        self.assertIn("выберите один из вариантов", state["messages"][-1]["text"])
        state = self.action(state, "services")
        self.assertEqual(state["stage"], "services")
        home = self.action(state, "menu")
        self.assertEqual(home["section"], "home")
        self.assertEqual(home["messages"], [])

    def test_full_lead_flow_writes_only_after_confirm(self):
        state = self.draft()
        self.assertEqual(state["stage"], "draft")
        self.assertEqual(self.rows("SELECT id FROM leads"), [])
        state = self.action(state, "confirm")
        self.assertEqual(state["messages"][-1]["variant"], "success")
        self.assertIn("для обработки сотрудником", state["messages"][-1]["text"])
        self.assertEqual(
            self.rows("SELECT source, service, name, contact, status FROM leads"),
            [("bot_flow", "Аренда корта", "Тест Игрок", CONTACT, "new")],
        )

    def test_required_fields_and_phone_contact(self):
        state = self.action(self.action(self.state(), "lead"), "service:0")
        for _ in range(2):
            state = self.action(state, "skip")
        self.assertNotIn("skip", [action["value"] for action in state["actions"]])
        self.assertEqual(self.post(state, "text", "   ").status_code, 422)
        state = self.text(state, "1234")
        self.assertIn("имя", state["messages"][-1]["text"])
        state = self.text(state, "Тест Игрок")
        state = self.text(state, "контакт отсутствует")
        self.assertIn("телефон", state["messages"][-1]["text"])
        state = self.text(state, "+7 (000) 000-00-00")
        self.action(state, "confirm")
        self.assertEqual(self.rows("SELECT contact FROM leads"), [("+7 (000) 000-00-00",)])

    def test_conditional_questions(self):
        for index, has_level, has_coach in (
            (0, False, False), (1, False, True), (2, True, False), (3, False, True), (4, True, False),
        ):
            with self.subTest(service=index):
                state = self.action(self.action(self.state(), "lead"), f"service:{index}")
                prompts = []
                while any(action["value"] == "skip" for action in state["actions"]):
                    prompts.append(state["messages"][-1]["text"])
                    state = self.action(state, "skip")
                combined = " ".join(prompts).lower()
                self.assertEqual("уровень игры" in combined, has_level)
                self.assertEqual("тренеру" in combined, has_coach)
                self.assertNotIn("игроков", combined)
                state = self.action(state, "cancel")
                self.action(state, "new")

    def test_corporate_request(self):
        state = self.action(self.action(self.state(), "lead"), "other")
        state = self.action(state, "corporate")
        for prompt, answer in (
            ("дату", "20 декабря"), ("продолжительность", "2 часа"),
            ("формат", "Тренировка"), ("гостей", "12"),
        ):
            self.assertIn(prompt, state["messages"][-1]["text"])
            if prompt == "гостей":
                state = self.text(state, "-5")
                self.assertIn("положительным", state["messages"][-1]["text"])
            state = self.text(state, answer)
        state = self.action(state, "skip")
        state = self.text(self.text(state, "Тест Игрок"), CONTACT)
        self.action(state, "confirm")
        self.assertEqual(
            self.rows("SELECT service, event_date, event_duration, event_format, guest_count FROM leads"),
            [("Другой вопрос", "20 декабря", "2 часа", "Тренировка", 12)],
        )

    def test_other_question(self):
        state = self.action(self.action(self.state(), "lead"), "other")
        state = self.action(state, "general")
        state = self.text(state, "Вопрос о дне рождения")
        state = self.text(self.text(state, "Тест Игрок"), CONTACT)
        self.action(state, "confirm")
        self.assertEqual(
            self.rows("SELECT service, problem_text FROM leads"),
            [("Другой вопрос", "Вопрос о дне рождения")],
        )

    def test_edit_requires_new_confirmation(self):
        old = self.draft()
        state = self.action(old, "edit")
        state = self.action(state, "field:name")
        state = self.text(state, "Демо Игрок")
        self.assertNotEqual(self.draft_id(old), self.draft_id(state))
        stale = self.post(state, "action", "confirm", draft_id=self.draft_id(old))
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.rows("SELECT id FROM leads"), [])
        self.action(state, "confirm")
        self.assertEqual(self.rows("SELECT name FROM leads"), [("Демо Игрок",)])

    def test_cancel_and_text_are_not_confirmation(self):
        draft = self.draft()
        draft = self.text(draft, "Отправить заявку")
        self.assertEqual(self.rows("SELECT id FROM leads"), [])
        state = self.action(draft, "cancel")
        self.assertIn("отменена", state["messages"][-1]["text"])
        cancelled = self.post(draft, "action", "confirm", draft_id=self.draft_id(draft))
        self.assertEqual(cancelled.status_code, 409)
        self.assertEqual(self.rows("SELECT id FROM leads"), [])

    def test_repeated_confirmation(self):
        state = self.draft()
        self.action(state, "confirm")
        replay = self.ok(self.post(state, "action", "confirm", draft_id=self.draft_id(state)))
        self.assertIn("сохранена", replay["notice"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM leads"), [(1,)])

    def test_parallel_confirmation(self):
        state = self.draft()
        cookie = self.client.cookies.get(COOKIE)
        gate = Barrier(2, timeout=5)

        def submit():
            with TestClient(self.app, cookies={COOKIE: cookie}) as client:
                gate.wait()
                return self.post(state, "action", "confirm", draft_id=self.draft_id(state), client=client)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = [pool.submit(submit) for _ in range(2)]
            self.assertEqual([response.result().status_code for response in responses], [200, 200])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM leads"), [(1,)])

    def test_storage_enforces_uniqueness_without_session_lock(self):
        gate = Barrier(2, timeout=5)
        storage = Storage(self.db)

        def save():
            gate.wait()
            return storage.save_lead(
                session_id="test-session", draft_id="test-draft", source="ai_consultant",
                service="Аренда корта", values={"name": "Демо", "contact": CONTACT},
                problem_text="Тест SQLite", missing_info=[],
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = [pool.submit(save) for _ in range(2)]
            self.assertEqual(receipts[0].result(), receipts[1].result())
        self.assertEqual(self.rows("SELECT source, COUNT(*) FROM leads"), [("ai_consultant", 1)])

    def test_feedback_is_separate_and_replay_does_not_duplicate(self):
        state = self.action(self.state(), "feedback")
        self.text(state, "Тестовая обратная связь")
        self.assertEqual(self.post(state, "text", "Тестовая обратная связь").status_code, 409)
        self.assertEqual(self.rows("SELECT message_text FROM feedback"), [("Тестовая обратная связь",)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM leads"), [(0,)])

    def test_schema_and_restart_durability(self):
        self.action(self.draft(), "confirm")
        self.text(self.action(self.state(), "feedback"), "Сообщение для проверки")
        cookie = self.client.cookies.get(COOKIE)
        with TestClient(create_app(self.db), cookies=self.client.cookies) as restarted:
            self.assertEqual(self.state(restarted)["messages"], [])
            self.assertNotEqual(cookie, restarted.cookies.get(COOKIE))
            self.assertEqual(self.rows("SELECT COUNT(*) FROM leads"), [(1,)])
            self.assertEqual(self.rows("SELECT COUNT(*) FROM feedback"), [(1,)])
        mandatory = {
            "leads": {"id", "session_id", "source", "service", "name", "contact", "problem_text",
                      "agent_summary", "missing_info", "status", "created_at"},
            "feedback": {"id", "session_id", "message_text", "created_at"},
        }
        for table, fields in mandatory.items():
            self.assertTrue(fields <= {column[1] for column in self.rows(f"PRAGMA table_info({table})")})

    def test_isolation_refresh_and_foreign_draft(self):
        draft = self.draft()
        self.assertEqual(self.state(), draft)
        with TestClient(self.app) as other:
            state = self.state(other)
            self.assertNotEqual(self.client.cookies.get(COOKIE), other.cookies.get(COOKIE))
            self.assertNotEqual(state["token"], draft["token"])
            self.assertNotIn(CONTACT, str(state))
            response = self.post(state, "action", "confirm", draft_id=self.draft_id(draft), client=other)
            self.assertEqual(response.status_code, 409)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM leads"), [(0,)])

    def test_invalid_requests_and_csrf(self):
        state = self.state()
        payload = {"kind": "action", "value": "services", "revision": 0}
        self.assertEqual(self.client.post("/api/chat", json=payload).status_code, 403)
        headers = {"X-Chat-Token": state["token"]}
        for invalid in (
            {**payload, "source": "ai_consultant"},
            {**payload, "session_id": "forged"},
            {**payload, "revision": "0"},
            {**payload, "value": "x" * 601},
        ):
            self.assertEqual(self.client.post("/api/chat", headers=headers, json=invalid).status_code, 422)
        self.assertEqual(self.post(state, "action", "unknown").status_code, 409)
        self.assertEqual(self.client.post("/api/chat", headers=headers, content="x").status_code, 415)
        self.assertEqual(self.client.post(
            "/api/chat", headers={**headers, "Content-Type": "application/json"}, content="x" * 8193,
        ).status_code, 413)

    def test_expired_sessions_and_capacity(self):
        compact = create_app(self.db, sessions=Sessions(capacity=1))
        with TestClient(compact) as first, TestClient(compact) as second:
            before = self.state(first)
            first_view = self.ok(self.post(before, "action", "lead", client=first))
            self.ok(self.post(first_view, "text", "Тест первого посетителя", client=first))
            self.assertNotIn("первого посетителя", str(self.state(second)))
            stale = self.post(before, "action", "services", client=first)
            self.assertEqual(stale.status_code, 409)
            self.assertNotIn("state", stale.json())
        expiring = create_app(self.db, sessions=Sessions(idle_seconds=0))
        with TestClient(expiring) as client:
            expired = self.state(client)
            self.assertEqual(self.post(expired, "action", "services", client=client).status_code, 409)

    def test_history_is_bounded(self):
        state = self.action(self.state(), "lead")
        for index in range(25):
            state = self.text(state, f"Ввод {index}")
        self.assertEqual(len(state["messages"]), 40)
        self.assertIn("Ввод 24", str(state["messages"]))
        self.assertNotIn("Ввод 0", str(state["messages"]))

    def test_server_history_contains_separate_sections_and_is_bounded(self):
        sessions = Sessions()
        with TestClient(create_app(self.db, sessions=sessions)) as client:
            state = self.state(client)
            state = self.ok(self.post(state, "action", "lead", client=client))
            for index in range(21):
                state = self.ok(self.post(state, "text", f"Ответ {index}", client=client))
            state = self.ok(self.post(state, "action", "feedback", client=client))
            state = self.ok(self.post(state, "text", "Тестовая обратная связь", client=client))
            with sessions.borrow(client.cookies.get(COOKIE)) as server_session:
                self.assertEqual(len(server_session.history), 40)
                self.assertEqual({entry["section"] for entry in server_session.history}, {"lead", "feedback"})
            self.assertNotIn("Ответ 20", str(state))
            self.assertNotIn("history", state)

    def test_user_text_is_serialized_and_frontend_uses_safe_dom(self):
        markup = '<b data-demo="text">Проверка</b>'
        state = self.text(self.action(self.state(), "lead"), markup)
        self.assertEqual(state["messages"][-2]["text"], markup)
        script = self.client.get("/static/chat.js").text
        self.assertIn("node.textContent = text", script)
        self.assertNotIn("innerHTML", script)
        self.assertEqual(self.client.get("/api/chat").headers["Cache-Control"], "no-store")

    def test_storage_failure_is_retriable_and_logs_omit_data(self):
        state = self.draft()
        with self.assertLogs("app", level="ERROR") as logs:
            with patch.object(Storage, "save_lead", side_effect=sqlite3.OperationalError(CONTACT)):
                response = self.post(state, "action", "confirm", draft_id=self.draft_id(state))
            self.assertEqual(response.status_code, 503)
        self.assertNotIn(CONTACT, response.text)
        self.assertEqual(logs.output, ["ERROR:app:SQLite operation failed"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM leads"), [(0,)])
        self.assertEqual(self.state(), state)
        self.action(state, "confirm")

    def test_ai_placeholder_and_no_outbound_connection(self):
        with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network call")):
            state = self.action(self.state(), "ai")
            self.assertEqual(state["section"], "ai")
            self.assertFalse(state["expects_text"])
            self.assertIn("пока недоступен", state["messages"][-1]["text"])
            self.assertEqual(self.action(state, "services")["stage"], "services")
            self.action(self.state(), "menu")
            self.action(self.draft(), "confirm")
            self.text(self.action(self.state(), "feedback"), "Тест без API")

    def test_navigation_scopes_visible_content(self):
        lead = self.draft()
        for action, section in (("menu", "home"), ("services", "services"), ("faq", "faq"),
                                ("feedback", "feedback"), ("ai", "ai"), ("lead", "lead")):
            state = self.action(self.state(), action)
            self.assertEqual(state["section"], section)
            self.assertEqual(self.state(), state)
            if section in {"home", "services", "faq"}:
                self.assertEqual(state["messages"], [])
                self.assertFalse(state["expects_text"])
            if section != "lead":
                self.assertNotIn(CONTACT, str(state))
        self.assertEqual(state["messages"], lead["messages"])
        self.assertEqual(self.draft_id(state), self.draft_id(lead))

    def test_catalog_direct_service(self):
        catalog = self.action(self.state(), "services")
        state = self.action(catalog, "start:2")
        self.assertEqual(state["lead_subject"], "Групповая тренировка")
        self.assertEqual(state["stage"], "collect")
        self.assertIn("уровень игры", state["messages"][-1]["text"])
        self.assertNotIn("Выберите услугу", str(state["messages"]))
        self.assertEqual(self.rows("SELECT id FROM leads"), [])

    def test_home_trial_direct_service(self):
        home = self.state()
        self.assertEqual(home["trial"]["price"], "6 000 ₽")
        state = self.action(home, home["trial"]["action"])
        self.assertEqual(state["lead_subject"], "Пробное индивидуальное занятие")
        self.assertEqual(state["stage"], "collect")
        self.assertNotIn("Выберите услугу", str(state["messages"]))

    def test_home_question_moves_to_consultation_without_network_or_storage(self):
        question = "Подскажите, какая тренировка подходит новичку?"
        home = self.state()
        with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network call")):
            current = self.ok(self.post(home, "consult", " " + question + " "))

        self.assertEqual(current["section"], "ai")
        self.assertEqual(current["messages"][0], {"role": "user", "text": question})
        self.assertIn("пока недоступен", current["messages"][1]["text"])
        self.assertFalse(current["expects_text"])
        self.assertEqual(self.state(), current)
        lead = self.action(current, "lead")
        self.assertNotIn(question, str(lead))
        self.assertEqual(self.action(lead, "ai")["messages"], current["messages"])
        with TestClient(self.app) as other:
            state = self.state(other)
            other_ai = self.ok(self.post(state, "action", "ai", client=other))
            self.assertNotIn(question, str(other_ai))
        self.assertEqual(self.rows("SELECT id FROM leads"), [])
        self.assertEqual(self.rows("SELECT id FROM feedback"), [])

    def test_suggested_questions_use_consultation_entry(self):
        prompts = [
            "С чего начать новичку?", "Сколько стоит тренировка?",
            "Что взять с собой?", "Как выбрать тренера?",
        ]
        page = self.client.get("/").text
        current = self.state()
        for question in prompts:
            with self.subTest(question=question):
                self.assertIn(f">{question}</button>", page)
                current = self.ok(self.post(current, "consult", question))
                self.assertEqual(current["section"], "ai")
                self.assertEqual(current["messages"][-2]["text"], question)
                current = self.action(current, "menu")
                self.assertEqual(current["messages"], [])

    def test_empty_and_outdated_consultation_requests_are_rejected(self):
        home = self.state()
        for text in ("", "   "):
            self.assertEqual(self.post(home, "consult", text).status_code, 422)
            self.assertEqual(self.state(), home)
        services = self.action(home, "services")
        self.assertEqual(self.post(services, "consult", "Вопрос из каталога").status_code, 409)
        self.assertEqual(self.post(home, "consult", "Устаревший вопрос").status_code, 409)
        self.assertEqual(self.state(), services)

    def test_faq_direct_corporate_and_refresh(self):
        root = self.action(self.state(), "faq")
        state = self.action(root, "faq:0")
        self.assertEqual(self.state(), state)
        self.assertTrue(any(answer.get("action", {}).get("value") == "start:corporate"
                            for answer in state["answers"]))
        state = self.action(state, "start:corporate")
        self.assertEqual(state["lead_subject"], "Корпоративное мероприятие")
        self.assertIn("дату", state["messages"][-1]["text"])
        self.assertEqual(self.state(), state)

    def test_switch_service_requires_consent_to_discard_old_draft(self):
        old = self.draft()
        catalog = self.action(old, "services")
        self.assertEqual(self.post(catalog, "action", "confirm", draft_id=self.draft_id(old)).status_code, 409)
        decision = self.action(catalog, "start:1")
        self.assertIn("незавершённая заявка", decision["replacement"])
        self.assertFalse(decision["expects_text"])
        self.assertEqual(decision, self.state())
        self.assertEqual(self.post(decision, "action", "confirm", draft_id=self.draft_id(old)).status_code, 409)
        restored = self.action(decision, "resume")
        self.assertEqual(self.draft_id(restored), self.draft_id(old))
        decision = self.action(self.action(restored, "services"), "start:1")
        state = self.action(decision, "replace")
        self.assertEqual(state["lead_subject"], "Индивидуальная тренировка")
        self.assertEqual(self.post(state, "action", "confirm", draft_id=self.draft_id(old)).status_code, 409)
        self.assertNotIn(CONTACT, str(state))
        self.assertEqual(self.rows("SELECT id FROM leads"), [])

    def test_feedback_and_lead_visible_histories_do_not_mix(self):
        lead = self.draft()
        feedback = self.text(self.action(lead, "feedback"), "Сообщение для проверки раздельной истории")
        self.assertNotIn(CONTACT, str(feedback))
        home = self.action(feedback, "menu")
        self.assertEqual(home["messages"], [])
        restored = self.action(home, "lead")
        self.assertEqual(restored["messages"], lead["messages"])
        self.assertEqual(self.action(restored, "feedback")["messages"], feedback["messages"])
