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
    "lead": "Запись",
    "feedback": "Обратная связь",
    "ai": "ИИ-консультант",
}
OTHER = "Другой вопрос"
CORPORATE = "Корпоративное мероприятие"
TRIAL = "Пробное индивидуальное занятие"
RUSSIAN_COACH = "Российский тренер"
SPANISH_COACH = "Испанский тренер"
ACTIVE_LEAD_STAGES = {"collect", "edit_select", "edit_value", "draft"}
SAVED = "Заявка сохранена для обработки сотрудником клуба."
AI_INTENTS = (
    "Хочу попробовать падел.",
    "Помогите выбрать тренировку.",
    "Расскажите о ценах.",
    "Хочу записаться.",
)

GREETINGS = {
    "Аренда корта": (
        "Здравствуйте! В нашем клубе шесть панорамных кортов с профессиональным покрытием Mondo. "
        "Стоимость аренды — от 6 000 ₽ в час."
    ),
    "Индивидуальная тренировка": (
        "Здравствуйте! Индивидуальные тренировки подойдут как для освоения основ падела, "
        "так и для совершенствования техники и тактики игры."
    ),
    "Групповая тренировка": (
        "Здравствуйте! Групповые тренировки — отличная возможность развивать игровые навыки "
        "и знакомиться с другими игроками. Мы подбираем группы до четырёх человек с учётом уровня игры."
    ),
    TRIAL: (
        "Здравствуйте! Познакомьтесь с паделом на индивидуальном занятии с российским тренером. "
        "Всё необходимое уже включено в стоимость 6 000 ₽: тренер, корт, аренда ракетки и 4 фотографии."
    ),
    "Клубный турнир": (
        "Здравствуйте! Наши клубные турниры — это два часа динамичной игры в доброжелательной атмосфере "
        "под руководством опытного тренера. Отличная возможность проверить свои навыки "
        "и познакомиться с другими игроками."
    ),
    CORPORATE: (
        "Здравствуйте! Будем рады организовать мероприятие для вашей команды. Расскажите немного "
        "о ваших планах, чтобы мы могли предложить подходящий формат."
    ),
    OTHER: (
        "Здравствуйте! Расскажите, чем мы можем вам помочь. Передадим ваше обращение команде клуба."
    ),
}


class Field(NamedTuple):
    key: str
    title: str
    prompt: str
    placeholder: str
    skip: str | None = None


DATETIME = Field("desired_datetime", "Дата и время", "На какую дату и время вы хотели бы записаться?",
                 "Желаемая дата и время...", "Пока не определился")
RENT_DATETIME = DATETIME._replace(prompt="На какую дату и время вы хотели бы забронировать корт?")
TRIAL_DATETIME = DATETIME._replace(prompt="На какую дату и время вам было бы удобно записаться?")
TOURNAMENT_DATE = DATETIME._replace(title="Дата", prompt="На какую дату вы хотели бы записаться?",
                                   placeholder="Желаемая дата...")
COACH = Field("coach", "Тренер", "С каким тренером вы хотели бы заниматься?", "Предпочтения по тренеру...",
              "Нет предпочтений")
LEVEL = Field("level", "Уровень и опыт игры", "Как давно вы играете в падел?", "Ваш опыт игры...",
              "Затрудняюсь ответить")
LUNDA_RATING = Field("lunda_rating", "Рейтинг Lunda", "Укажите, пожалуйста, ваш рейтинг в приложении Lunda.",
                     "Например, 2.25", "У меня пока нет рейтинга")
COMMENT = Field("comment", "Комментарий", "Есть ли что-то ещё, что нам стоит знать?",
                "Дополнительные пожелания...", "Нет пожеланий")
OTHER_DESCRIPTION = COMMENT._replace(title="Описание обращения", prompt="Что вы хотели бы обсудить?",
                                     placeholder="Расскажите о вашем вопросе...", skip="Расскажу позже")
CORPORATE_FIELDS = (
    Field("event_date", "Дата мероприятия", "На какую дату вы планируете мероприятие?", "Дата мероприятия...",
          "Пока не определился"),
    Field("event_duration", "Продолжительность", "Сколько времени вы хотели бы провести в клубе?",
          "Например, 2 часа...", "Пока не знаю"),
    Field("event_format", "Формат", "Как вы хотели бы провести мероприятие?", "Формат мероприятия...",
          "Обсудим с администратором"),
    Field("guest_count", "Количество гостей", "Сколько гостей вы ожидаете?", "Количество гостей...",
          "Пока не знаю"),
)
SERVICE_FIELDS = {
    "Аренда корта": (RENT_DATETIME, COMMENT),
    "Индивидуальная тренировка": (COACH, DATETIME, COMMENT),
    "Групповая тренировка": (LEVEL, DATETIME, COMMENT),
    TRIAL: (TRIAL_DATETIME, COMMENT),
    "Клубный турнир": (LUNDA_RATING, TOURNAMENT_DATE, COMMENT),
    CORPORATE: (*CORPORATE_FIELDS, COMMENT),
    OTHER: (OTHER_DESCRIPTION,),
}
PROGRESS_LABELS = {
    "details": "Детали услуги",
    "contact": "Контактные данные",
    "review": "Подтверждение",
}
REQUIRED_FIELDS = (
    Field("name", "Имя", "Как к вам обращаться?", "Ваше имя..."),
    Field("contact", "Контакт", "Как с вами связаться? Подойдёт телефон или имя пользователя в Telegram.", "Телефон или Telegram..."),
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
        if chat.corporate:
            return CORPORATE
        return OTHER if chat.service_index is None else self.knowledge.services[chat.service_index]["title"]

    def _service_details(self, chat: Chat) -> dict | None:
        if chat.service_index is not None:
            return self.knowledge.services[chat.service_index]
        return None

    def _fields(self, chat: Chat) -> tuple[Field, ...]:
        return (*SERVICE_FIELDS[self._service(chat)], *REQUIRED_FIELDS)

    def _current_field(self, chat: Chat) -> Field:
        fields = self._fields(chat)
        if chat.stage == "edit_value":
            return next(field for field in fields if field.key == chat.editing)
        return fields[chat.step]

    def snapshot(self, session: Session) -> dict:
        chat = session.chat
        section = session.section
        lead_stage = "choose" if session.lead_picker else chat.stage
        visible = {"lead": chat.messages, "feedback": session.feedback.messages}.get(section, ())
        state = {
            "section": section,
            "stage": lead_stage if section == "lead" else section,
            "revision": session.revision,
            "token": session.token,
            "messages": list(visible),
            "actions": self._actions(session),
            "expects_text": section == "feedback" or (
                section == "lead" and lead_stage != "done" and not session.lead_picker
                and session.pending_entry is None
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
            state["assistant_active"] = not session.assistant_welcome
            state["assistant_intents"] = [] if state["assistant_active"] else AI_INTENTS
            state["messages"] = [*list(session.assistant.messages)[-39:], {
                "role": "bot", "text": "ИИ-консультант пока недоступен. Вы можете посмотреть услуги или перейти к записи.",
                "variant": "notice",
            }]
        elif section == "lead":
            if chat.stage in ACTIVE_LEAD_STAGES:
                progress = "review"
                if chat.stage in {"collect", "edit_value"}:
                    field = self._current_field(chat)
                    progress = "contact" if field.key in REQUIRED_KEYS else "details"
                    if not session.lead_picker:
                        state["lead_placeholder"] = field.placeholder
                        if field == COACH:
                            state["lead_help"] = self._service_details(chat)["coach_guidance"]
                if session.lead_picker:
                    state["lead_resume"] = {"service": self._service(chat), "step": PROGRESS_LABELS[progress]}
                    state["messages"] = []
                else:
                    state["lead_subject"] = self._service(chat)
                    state["lead_service"] = self._service_details(chat)
                    state["lead_progress"] = progress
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
            return navigation + [_action(f"start:{self._trial_index()}", "Записаться")]
        if section == "services":
            return navigation + [
                _action(f"start:{index}", "Записаться") for index in range(len(self.knowledge.services))
            ]
        if section == "faq":
            actions = [_action(f"faq:{index}", title) for index, title in enumerate(self.knowledge.faq)]
            if session.faq_index is not None:
                answers = list(self.knowledge.faq.values())[session.faq_index]
                actions.extend(item["action"] for item in answers if "action" in item)
            return navigation + actions
        if section == "lead":
            return navigation + self._lead_actions(session)
        if section == "ai":
            if not session.assistant_welcome:
                return navigation + [_action("ai:topics", "К выбору темы")]
            if session.assistant.messages:
                return navigation + [_action("ai:resume", "Продолжить диалог")]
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
        if session.lead_picker or stage == "choose":
            if session.lead_picker:
                actions.append(_action("lead:resume", "Продолжить запись"))
            actions.extend(
                _action(f"service:{index}", service["title"])
                for index, service in enumerate(self.knowledge.services)
            )
            actions.extend([_action("corporate", CORPORATE), _action("other", OTHER)])
            return actions
        elif stage in {"collect", "edit_value"}:
            field = self._current_field(chat)
            if field == COACH:
                actions.extend((_action("coach:ru", RUSSIAN_COACH), _action("coach:es", SPANISH_COACH)))
            if field.skip:
                actions.append(_action("skip", field.skip))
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
            return [_action("new", "Новая запись")]
        actions.append(_action("lead:pick", "К выбору услуги"))
        actions.append(_action("cancel", "Отмена"))
        return actions

    def handle(self, session: Session, kind: str, value: str, revision: int, draft_id: str | None):
        chat = session.chat
        if kind == "action" and value == "confirm":
            if session.section != "lead" or session.lead_picker or session.pending_entry is not None:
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
            notice = self._handle_action(session, value)
            session.revision += 1
            return notice
        elif session.section == "feedback":
            self.storage.save_feedback(session.id, value)
            session.feedback.say(value, role="user")
            session.feedback.say("Спасибо. Обратная связь сохранена.", variant="success")
        elif session.section != "lead" or session.lead_picker or session.pending_entry is not None or chat.stage == "done":
            raise FlowConflict
        elif chat.stage == "draft":
            return "Выберите действие под черновиком, чтобы отправить, изменить или отменить заявку."
        else:
            self._handle_lead_text(chat, value)
        session.revision += 1
        return None

    def _start_direct(self, session: Session, entry: str, *, replace: bool = False):
        session.section = "lead"
        chat = session.chat
        corporate = entry == "start:corporate"
        service = None if corporate or entry == "start:other" else int(entry.split(":")[1])
        if not replace and chat.stage in ACTIVE_LEAD_STAGES:
            if chat.corporate != corporate or chat.service_index != service:
                session.pending_entry = entry
            else:
                session.pending_entry = None
                session.lead_picker = True
                return "Эта запись уже начата. Вы можете продолжить с текущего шага."
            return None
        session.pending_entry = None
        session.lead_picker = False
        session.chat = Chat(service_index=service, corporate=corporate, session_history=session.history)
        self._begin(session.chat)

    def _handle_action(self, session: Session, value: str):
        chat = session.chat
        if value == "menu":
            session.section = "home"
        elif value == "faq":
            session.section = "faq"
            session.faq_index = 0
        elif value.startswith("faq:"):
            session.faq_index = int(value.split(":")[1])
        elif value == "lead":
            session.section = "lead"
        elif value == "feedback":
            session.section = "feedback"
        elif value in {"services", "ai"}:
            session.section = value
        elif value in {"ai:topics", "ai:resume"}:
            session.assistant_welcome = value == "ai:topics"
        elif value.startswith("start:"):
            return self._start_direct(session, value)
        elif value == "lead:pick":
            session.lead_picker = True
        elif value in {"resume", "lead:resume"}:
            session.pending_entry = None
            session.lead_picker = False
        elif value == "replace":
            self._start_direct(session, session.pending_entry, replace=True)
        elif value == "new":
            session.chat = Chat(session_history=session.history)
        elif value == "cancel":
            self._finish(chat)
            chat.say("Заявка отменена.", variant="notice")
        elif value.startswith("service:"):
            return self._start_direct(session, "start:" + value.split(":")[1])
        elif value in {"corporate", "other"}:
            return self._start_direct(session, "start:" + value)
        elif value == "skip":
            field = self._current_field(chat)
            chat.say(field.skip, role="user")
            if field == LUNDA_RATING:
                chat.values[field.key] = ""
            else:
                chat.values.pop(field.key, None)
            self._advance(chat)
        elif value in {"coach:ru", "coach:es"}:
            self._handle_lead_text(chat, RUSSIAN_COACH if value == "coach:ru" else SPANISH_COACH)
        elif value == "edit":
            chat.draft_id = None
            chat.stage = "edit_select"
            chat.say("Что нужно изменить?")
        elif value.startswith("field:"):
            chat.editing = value.split(":")[1]
            chat.stage = "edit_value"
            chat.say(self._current_field(chat).title, role="user")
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
        service = self._service(chat)
        if service == TRIAL:
            chat.values["coach"] = RUSSIAN_COACH
        chat.say(service, role="user")
        chat.say(GREETINGS[service] + "\n\n" + self._current_field(chat).prompt)

    def _prompt(self, chat: Chat):
        field = self._current_field(chat)
        chat.say(field.prompt)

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
        if self._service(chat) == TRIAL:
            fields.append({"label": COACH.title, "value": chat.values["coach"]})
        fields.extend(
            {
                "label": field.title,
                "value": "пока нет рейтинга" if field == LUNDA_RATING and chat.values[field.key] == ""
                else str(chat.values[field.key]),
            }
            for field in self._fields(chat) if field.key in chat.values
        )
        missing = [field.title for field in self._fields(chat) if field.key not in chat.values]
        chat.say("Ваша заявка", fields=fields, missing=missing, service=self._service_details(chat))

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
            problem_text=chat.values.get("comment") or service,
            missing_info=[field.key for field in self._fields(chat) if field.key not in chat.values],
        )
        self._finish(chat)
        chat.say(
            "Заявка отправлена", variant="success",
            description="Спасибо! Администратор свяжется с вами, чтобы обсудить детали.",
        )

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
    elif key == LUNDA_RATING.key:
        if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", text):
            return text, "Укажите рейтинг числом, например 2.25, или выберите «У меня пока нет рейтинга»."
        whole, _, fraction = text.replace(",", ".").partition(".")
        whole = whole.lstrip("0") or "0"
        fraction = fraction.rstrip("0")
        return (f"{whole}.{fraction}" if fraction else whole), None
    return text, None
