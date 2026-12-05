import os
from pathlib import Path
import re
import stat
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from bot_flow import (
    FlowConflict, REQUIRED_FIELDS, REQUIRED_KEYS, RUSSIAN_COACH, SERVICE_FIELDS,
    SPANISH_COACH, TRIAL, validate_field,
)
from sessions import LeadDraft, Session
from storage import Storage


FILES = ("services.md", "faq.md", "rules.md")
MAX_FILE_BYTES = 8_192
MAX_FILE_RESULT = 4_000
WORD = re.compile(r"[а-яa-z0-9]+", re.I)
STOP_WORDS = set("как что где когда за для можно или если есть сколько стоит цена цены мне нужна будет входит".split())
ALIASES = (
    {"нович", "никог", "попро", "пробн", "начин", "начат"},
    {"турни", "сорев", "lunda", "рейт"},
    {"забро", "брон", "аренд", "свобо", "слот"},
    {"сауна", "парил"}, {"экипи", "инвен", "ракет"},
    {"графи", "распи", "час", "откры", "работ"},
    {"коман", "корпо", "тимби"},
)


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class SearchArgs(StrictArgs):
    query: str = Field(min_length=1, max_length=250)


class ReadArgs(StrictArgs):
    filename: str = Field(json_schema_extra={"enum": list(FILES)}, min_length=1, max_length=64)


ShortText = Annotated[str, StringConstraints(min_length=1, max_length=160)]


class DraftArgs(StrictArgs):
    service: str = Field(json_schema_extra={"enum": list(SERVICE_FIELDS)}, max_length=60)
    summary: str = Field(min_length=1, max_length=300)
    name: ShortText | None = None
    contact_ref: ShortText | None = Field(default=None, description="Метка [контакт N] из диалога")
    desired_datetime: ShortText | None = None
    coach: ShortText | None = Field(default=None, json_schema_extra={
        "enum": [RUSSIAN_COACH, SPANISH_COACH, None],
    })
    level: ShortText | None = None
    comment: ShortText | None = None
    event_date: ShortText | None = None
    event_duration: ShortText | None = None
    event_format: ShortText | None = None
    guest_count: int | None = Field(default=None, ge=1, le=9_999_999)
    lunda_rating: str | None = Field(default=None, max_length=32, description='Число строкой или "" при явном отсутствии рейтинга')


class ConfirmArgs(StrictArgs):
    draft_id: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")
    revision: int = Field(ge=0)


def _words(text: str) -> set[str]:
    return {word[:5] for word in WORD.findall(text.lower().replace("ё", "е"))
            if len(word) > 2 and word not in STOP_WORDS}


class KnowledgeTools:
    def __init__(self, path: Path):
        self.path = path

    def read(self, args: ReadArgs) -> dict:
        if args.filename not in FILES:
            return {"error": "file_not_allowed"}
        try:
            directory = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fd = os.open(args.filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                with os.fdopen(fd, "rb") as file:
                    if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                        return {"error": "file_unavailable"}
                    content = file.read(MAX_FILE_BYTES).decode("utf-8", errors="ignore")
            finally:
                os.close(directory)
        except OSError:
            return {"error": "file_unavailable"}
        return {"source": args.filename, "text": content[:MAX_FILE_RESULT]}

    def search(self, args: SearchArgs) -> dict:
        query = _words(args.query)
        expanded = set().union(*(group for group in ALIASES if group & query)) - query
        ranked = []
        for filename in FILES:
            data = self.read(ReadArgs(filename=filename))
            if "text" not in data:
                continue
            blocks = (data["text"].splitlines()[3:] if filename != "faq.md"
                      else re.split(r"^### ", data["text"], flags=re.MULTILINE)[1:])
            for block in blocks:
                fragment = re.split(r"\n(?:## |\[)", block, maxsplit=1)[0].strip()
                terms = _words(fragment)
                score = 3 * len(query & terms) + min(2, len(expanded & terms))
                if score:
                    ranked.append((score, {"source": filename, "text": fragment[:720]}))
        ranked.sort(key=lambda hit: hit[0], reverse=True)
        return {"matches": [result for _, result in ranked[:4]]}


def draft_fields(service: str):
    return (*SERVICE_FIELDS[service], *REQUIRED_FIELDS)


def prepare_lead_draft(
    args: DraftArgs, *, user_messages: list[str], contacts: dict[str, str],
    previous: LeadDraft | None = None,
) -> tuple[LeadDraft | None, dict]:
    if args.service not in SERVICE_FIELDS:
        return None, {"error": "invalid_service"}
    if any("\x00" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value)
           for value in args.model_dump().values() if isinstance(value, str)):
        return None, {"error": "invalid_arguments"}
    fields = draft_fields(args.service)
    updates = args.model_dump(exclude_unset=True, exclude={"service", "summary"})
    if "contact_ref" in updates:
        ref = updates.pop("contact_ref")
        if ref is not None and ref not in contacts:
            return None, {"error": "invalid_contact_reference"}
        updates["contact"] = contacts.get(ref)
    if previous and previous.service != args.service:
        previous = None
    values = previous.values.copy() if previous else {}
    labels = {item.key: item.title for item in fields}
    for key, value in updates.items():
        if key not in labels:
            if value is not None:
                return None, {"error": "field_not_applicable", "field": key}
            continue
        if value is None:
            values.pop(key, None)
            continue
        if key == "name" and not any(
            re.search(rf"(?<!\w){re.escape(value)}(?!\w)", line, re.I) for line in user_messages
        ) and values.get(key) != value:
            return None, {"error": "name_not_provided"}
        if key == "coach" and value not in {RUSSIAN_COACH, SPANISH_COACH}:
            return None, {"error": "invalid_coach"}
        if key == "lunda_rating" and value == "":
            values[key] = ""
            continue
        normalized, error = validate_field(key, str(value))
        if error:
            return None, {"error": "invalid_field", "field": key, "message": error}
        values[key] = normalized
    if args.service == TRIAL:
        values["coach"] = RUSSIAN_COACH
    summary = args.summary
    for ref, contact in contacts.items():
        summary = summary.replace(contact, "").replace(ref, "")
    summary = summary.strip() or args.service
    draft = LeadDraft(args.service, values, previous.problem_text if previous else summary, summary)
    missing = [labels[key] for key in ("name", "contact") if key not in values]
    return draft, {"ready": not missing, "missing_required": missing}


def save_confirmed_lead(storage: Storage, session: Session, args: ConfirmArgs) -> int:
    # Called only by the authenticated UI handler while holding this session's lock.
    chat = session.assistant
    draft = chat.draft
    if session.section != "ai" or session.assistant_welcome or chat.pending:
        raise FlowConflict
    if chat.confirmed_id == args.draft_id:
        receipt = storage.receipt(session.id, args.draft_id)
        if receipt is not None:
            return receipt
    if (args.revision != session.revision or chat.stage != "draft" or draft is None
            or draft.id != args.draft_id or not REQUIRED_KEYS.issubset(draft.values)
            or draft.service not in SERVICE_FIELDS
            or any(validate_field(key, draft.values[key])[1] for key in REQUIRED_KEYS)):
        raise FlowConflict
    return storage.save_lead(
        session_id=session.id, draft_id=draft.id, source="ai_consultant", service=draft.service,
        values=draft.values, problem_text=draft.problem_text, agent_summary=draft.summary,
        missing_info=[item.key for item in draft_fields(draft.service) if item.key not in draft.values],
    )


MODEL_TOOLS = {
    "search_knowledge": (SearchArgs, "Найти факты о клубе по короткому запросу. Возвращает фрагменты с источниками."),
    "read_knowledge_file": (ReadArgs, "Прочитать services.md, faq.md или rules.md из базы клуба."),
    "prepare_lead_draft": (DraftArgs, "Подготовить черновик по просьбе клиента. service и summary обязательны. "
                          "Передавай только сообщённые данные. Для правок отсутствующее поле сохраняет прежнее "
                          "значение, null очищает поле. Для контакта используй метку из сообщения клиента."),
}
TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": name, "description": description, "parameters": schema.model_json_schema(),
    }}
    for name, (schema, description) in MODEL_TOOLS.items()
]
