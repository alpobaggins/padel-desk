from typing import NamedTuple
import re
import secrets

from club_knowledge import ClubKnowledge
from sessions import Chat, Session
from storage import Storage


MENU = {
    "menu": "Главная",
    "services": "Услуги",
    "faq": "Частые вопросы",
    "lead": "Оставить заявку",
    "feedback": "Обратная связь",
    "ai": "ИИ-консультант",
}
OTHER = "Другой вопрос"
CORPORATE = "Корпоративное мероприятие"
TRIAL = "Пробное индивидуальное занятие"
ACTIVE_LEAD_STAGES = {"collect", "edit_select", "edit_value", "draft"}
SAVED = "Заявка сохранена для обработки сотрудником клуба."


class Field(NamedTuple):
    key: str
    title: str
    prompt: str


DATETIME = Field("desired_datetime", "Дата и время", "Укажите желаемые дату и время.")
COACH = Field("coach", "Тренер", "Есть ли предпочтения по тренеру?")
LEVEL = Field("level", "Уровень игры", "Укажите ваш уровень игры.")
COMMENT = Field("comment", "Комментарий", "Добавите комментарий к заявке?")
CORPORATE_FIELDS = (
    Field("event_date", "Дата мероприятия", "На какую дату планируется мероприятие?"),
    Field("event_duration", "Продолжительность", "Какую продолжительность вы планируете?"),
    Field("event_format", "Формат", "Какой формат мероприятия вы рассматриваете?"),
    Field("guest_count", "Количество гостей", "Сколько гостей вы ожидаете?"),
)
REQUIRED_FIELDS = (
    Field("name", "Имя", "Как к вам обращаться?"),
    Field("contact", "Контакт", "Оставьте один контакт: телефон или имя пользователя в Telegram."),
)
REQUIRED_KEYS = {field.key for field in REQUIRED_FIELDS}


class FlowConflict(Exception):
    pass


def _action(value: str, label: str, **details):
    return {"value": value, "label": label, **details}


class BotFlow:
    def __init__(self, knowledge: ClubKnowledge, storage: Storage):
        self.knowledge = knowledge
        self.storage = storage

    def _service(self, chat: Chat) -> str:
        return OTHER if chat.service_index is None else self.knowledge.services[chat.service_index]["title"]

    def _fields(self, chat: Chat) -> tuple[Field, ...]:
        if chat.corporate:
            details = (*CORPORATE_FIELDS, COMMENT)
        else:
            details = (COMMENT,)
            if chat.service_index is not None:
                details = (DATETIME, *details)
            service = self._service(chat)
            if service in {"Индивидуальная тренировка", "Пробное индивидуальное занятие"}:
                details = (COACH, *details)
            if service in {"Групповая тренировка", "Клубный турнир"}:
                details = (LEVEL, *details)
        return (*details, *REQUIRED_FIELDS)

    def _current_field(self, chat: Chat) -> Field:
        fields = self._fields(chat)
        if chat.stage == "edit_value":
            return next(field for field in fields if field.key == chat.editing)
        return fields[chat.step]

    def snapshot(self, session: Session) -> dict:
        chat = session.chat
        section = session.section
        visible = {"lead": chat.messages, "feedback": session.feedback.messages}.get(section, ())
        state = {
            "section": section,
            "stage": chat.stage if section == "lead" else section,
            "revision": session.revision,
            "token": session.token,
            "messages": list(visible),
            "actions": self._actions(session),
            "expects_text": section == "feedback" or (
                section == "lead" and chat.stage != "done" and session.pending_entry is None
            ),
        }
        if section == "home":
            trial = self._trial_index()
            state["trial"] = {**self.knowledge.services[trial], "action": f"start:{trial}"}
        elif section == "services":
            state["catalog"] = self.knowledge.services
        elif section == "faq":
            state["categories"] = list(self.knowledge.faq)
            if session.faq_index is not None:
                title = state["categories"][session.faq_index]
                state["category"] = session.faq_index
                state["answers"] = self.knowledge.faq[title]
        elif section == "ai":
            state["messages"] = [*list(session.assistant.messages)[-39:], {
                "role": "bot", "text": "ИИ-консультант пока недоступен. Вы можете посмотреть услуги или оставить заявку.",
                "variant": "notice",
            }]
        elif section == "lead":
            if chat.stage not in {"choose", "other", "done"}:
                state["lead_subject"] = CORPORATE if chat.corporate else self._service(chat)
            if session.pending_entry is not None:
                state["replacement"] = (
                    "У вас уже есть незавершённая заявка. Продолжить её или начать новую?"
                )
        return state

    def _trial_index(self) -> int:
        return next(index for index, item in enumerate(self.knowledge.services) if item["title"] == TRIAL)

    def _actions(self, session: Session) -> list:
        navigation = [_action(value, label) for value, label in MENU.items()]
        section = session.section
        if section == "home":
            return navigation + [_action(f"start:{self._trial_index()}", "Оставить заявку")]
        if section == "services":
            return navigation + [
                _action(f"start:{index}", "Оставить заявку") for index in range(len(self.knowledge.services))
            ]
        if section == "faq":
            actions = [_action(f"faq:{index}", title) for index, title in enumerate(self.knowledge.faq)]
            if session.faq_index is not None:
                answers = list(self.knowledge.faq.values())[session.faq_index]
                actions.extend(item["action"] for item in answers if "action" in item)
            return navigation + actions
        if section == "lead":
            return navigation + self._lead_actions(session)
        return navigation

    def _lead_actions(self, session: Session) -> list:
        if session.pending_entry is not None:
            return [
                _action("resume", "Продолжить текущую"),
                _action("replace", "Начать новую"),
            ]
        chat = session.chat
        stage = chat.stage
        actions = []
        if stage == "choose":
            actions = [
                _action(f"service:{index}", service["title"])
                for index, service in enumerate(self.knowledge.services)
            ]
            actions.append(_action("other", OTHER))
        elif stage == "other":
            actions = [_action("corporate", CORPORATE), _action("general", "Другое обращение")]
        elif stage in {"collect", "edit_value"}:
            field = self._current_field(chat)
            if field.key not in REQUIRED_KEYS:
                label = "Очистить поле" if stage == "edit_value" and field.key in chat.values else "Пропустить"
                actions.append(_action("skip", label))
            if stage == "edit_value":
                actions.append(_action("edit", "К полям заявки"))
        elif stage == "edit_select":
            actions = [_action(f"field:{field.key}", field.title) for field in self._fields(chat)]
            actions.append(_action("review", "К черновику"))
        elif stage == "draft":
            actions = [
                _action("confirm", "Отправить заявку", draft_id=chat.draft_id),
                _action("edit", "Изменить"),
            ]
        elif stage == "done":
            return [_action("new", "Новая заявка")]
        actions.append(_action("cancel", "Отмена"))
        return actions

    def handle(self, session: Session, kind: str, value: str, revision: int, draft_id: str | None):
        chat = session.chat
        if kind == "action" and value == "confirm":
            if session.section != "lead" or session.pending_entry is not None:
                raise FlowConflict
            if draft_id and self.storage.receipt(session.id, draft_id) is not None:
                return SAVED
            if chat.stage != "draft" or draft_id is None or draft_id != chat.draft_id:
                raise FlowConflict
        if revision != session.revision:
            raise FlowConflict
        if kind == "action":
            if value not in {action["value"] for action in self._actions(session)}:
                raise FlowConflict
            self._handle_action(session, value)
        elif session.section == "feedback":
            self.storage.save_feedback(session.id, value)
            session.feedback.say(value, role="user")
            session.feedback.say("Спасибо. Обратная связь сохранена.", variant="success")
        elif session.section != "lead" or session.pending_entry is not None or chat.stage == "done":
            raise FlowConflict
        elif chat.stage == "draft":
            return "Выберите действие под черновиком, чтобы отправить, изменить или отменить заявку."
        else:
            self._handle_lead_text(chat, value)
        session.revision += 1
        return None

    def _open_lead(self, session: Session):
        session.section = "lead"
        if not session.chat.messages:
            session.chat.say("Выберите услугу или категорию обращения.")

    def _start_direct(self, session: Session, entry: str, *, replace: bool = False):
        session.section = "lead"
        chat = session.chat
        corporate = entry == "start:corporate"
        service = None if corporate else int(entry.split(":")[1])
        if not replace and chat.stage in ACTIVE_LEAD_STAGES:
            if chat.corporate != corporate or chat.service_index != service:
                session.pending_entry = entry
            else:
                session.pending_entry = None
            return
        session.pending_entry = None
        session.chat = Chat(service_index=service, corporate=corporate, session_history=session.history)
        self._begin(session.chat)

    def _handle_action(self, session: Session, value: str):
        chat = session.chat
        if value == "menu":
            session.section = "home"
        elif value == "faq":
            session.section = "faq"
            session.faq_index = None
        elif value.startswith("faq:"):
            session.faq_index = int(value.split(":")[1])
        elif value == "lead":
            self._open_lead(session)
        elif value == "feedback":
            session.section = "feedback"
            if not session.feedback.messages:
                session.feedback.say("Напишите, что вы хотите передать команде клуба.")
        elif value in {"services", "ai"}:
            session.section = value
        elif value.startswith("start:"):
            self._start_direct(session, value)
        elif value == "resume":
            session.pending_entry = None
        elif value == "replace":
            self._start_direct(session, session.pending_entry, replace=True)
        elif value == "new":
            session.chat = Chat(session_history=session.history)
            self._open_lead(session)
        elif value == "cancel":
            self._finish(chat)
            chat.say("Заявка отменена.", variant="notice")
        elif value.startswith("service:"):
            chat.service_index = int(value.split(":")[1])
            self._begin(chat)
        elif value == "other":
            chat.stage = "other"
            chat.say("Уточните, с чем помочь.")
        elif value in {"corporate", "general"}:
            chat.corporate = value == "corporate"
            self._begin(chat)
        elif value == "skip":
            chat.values.pop(self._current_field(chat).key, None)
            self._advance(chat)
        elif value == "edit":
            chat.draft_id = None
            chat.stage = "edit_select"
            chat.say("Что нужно изменить?")
        elif value.startswith("field:"):
            chat.editing = value.split(":")[1]
            chat.stage = "edit_value"
            self._prompt(chat)
        elif value == "review":
            self._review(chat)
        elif value == "confirm":
            self._confirm(session)

    @staticmethod
    def _finish(chat: Chat):
        chat.stage = "done"
        chat.values.clear()
        chat.service_index = None
        chat.corporate = False
        chat.step = 0
        chat.editing = None
        chat.draft_id = None

    def _begin(self, chat: Chat):
        chat.stage = "collect"
        chat.step = 0
        chat.say(f"Оформляем заявку: {CORPORATE if chat.corporate else self._service(chat)}.")
        self._prompt(chat)

    def _prompt(self, chat: Chat):
        field = self._current_field(chat)
        hint = " Можно пропустить." if field.key not in REQUIRED_KEYS else ""
        chat.say(field.prompt + hint)

    def _advance(self, chat: Chat):
        if chat.stage == "edit_value":
            self._review(chat)
            return
        chat.step += 1
        if chat.step == len(self._fields(chat)):
            self._review(chat)
        else:
            self._prompt(chat)

    def _review(self, chat: Chat):
        chat.stage = "draft"
        chat.draft_id = secrets.token_urlsafe(24)
        fields = [{"label": "Услуга или категория", "value": self._service(chat)}]
        if chat.corporate:
            fields.append({"label": "Формат обращения", "value": CORPORATE})
        fields.extend(
            {"label": field.title, "value": str(chat.values[field.key])}
            for field in self._fields(chat) if field.key in chat.values
        )
        missing = [field.title for field in self._fields(chat) if field.key not in chat.values]
        chat.say("Черновик заявки", fields=fields, missing=missing)

    def _confirm(self, session: Session):
        chat = session.chat
        if not chat.draft_id or not REQUIRED_KEYS.issubset(chat.values):
            raise FlowConflict
        service = self._service(chat)
        self.storage.save_lead(
            session_id=session.id,
            draft_id=chat.draft_id,
            source="bot_flow",
            service=service,
            values=chat.values,
            problem_text=chat.values.get("comment") or (CORPORATE if chat.corporate else service),
            missing_info=[field.key for field in self._fields(chat) if field.key not in chat.values],
        )
        self._finish(chat)
        chat.say(SAVED, variant="success")

    def _handle_lead_text(self, chat: Chat, text: str):
        chat.say(text, role="user")
        if chat.stage not in {"collect", "edit_value"}:
            chat.say("Пожалуйста, выберите один из вариантов в чате.")
            return
        field = self._current_field(chat)
        value, error = _validate(field.key, text)
        if error:
            chat.say(error, variant="notice")
            return
        chat.values[field.key] = value
        self._advance(chat)


def _validate(key: str, text: str) -> tuple[str | int, str | None]:
    if key == "name":
        if (
            len(text) > 80
            or not any(char.isalpha() for char in text)
            or not all(char.isalpha() or char in " .'’-‐" for char in text)
        ):
            return text, "Укажите имя обычным текстом."
    elif key == "contact":
        phone = re.fullmatch(r"\+?[0-9() .-]+", text) and 7 <= sum(c.isdigit() for c in text) <= 15
        telegram = re.fullmatch(r"(?:@|(?:https://)?t\.me/)[A-Za-z0-9_]{1,32}", text)
        if not (phone or telegram):
            return text, "Укажите телефон или контакт в Telegram, например @имя латиницей."
    elif key == "guest_count":
        if not re.fullmatch(r"[1-9][0-9]{0,6}", text):
            return text, "Укажите количество гостей целым положительным числом."
        return int(text), None
    return text, None
