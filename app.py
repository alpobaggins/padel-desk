from contextlib import asynccontextmanager
import logging
from pathlib import Path
import secrets
import sqlite3
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from agent_runtime import AgentRuntime
from ai_client import AIClient, AIConfig, AIError
from bot_flow import BotFlow, FlowConflict
from club_knowledge import ClubKnowledge
from sessions import SessionCapacityError, Sessions
from storage import Storage


ROOT = Path(__file__).resolve().parent
COOKIE = "padel_session"
MAX_EVENT_BYTES = 8192
LOGGER = logging.getLogger(__name__)


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["action", "text", "consult"]
    value: str = Field(min_length=1, max_length=600)
    revision: int = Field(ge=0)
    draft_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{32}$")

    @field_validator("value")
    @classmethod
    def normalize_value(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError("Invalid input")
        return value


async def read_event(request: Request) -> Event:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Ожидается сообщение в формате JSON.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_EVENT_BYTES:
            raise HTTPException(413, "Сообщение слишком длинное.")
        body.extend(chunk)
    try:
        return Event.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Проверьте сообщение и повторите отправку.") from None


def create_app(db_path: Path | None = None, *, sessions: Sessions | None = None,
               ai_client: AIClient | None = None, configure_ai: bool | None = None) -> FastAPI:
    storage = Storage(db_path if db_path is not None else ROOT / "data" / "bot.sqlite3")
    sessions = sessions if sessions is not None else Sessions()
    knowledge = ClubKnowledge(ROOT / "knowledge")
    flow = BotFlow(knowledge, storage)
    assistant = AgentRuntime(ROOT, knowledge, storage, sessions)
    if configure_ai is None:
        configure_ai = db_path is None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        storage.initialize()
        configured_client = None
        if configure_ai and ai_client is None:
            try:
                config = AIConfig.load(ROOT / ".env")
                if config:
                    configured_client = AIClient(config)
            except (AIError, OSError):
                LOGGER.warning("AI Studio configuration unavailable")
        assistant.client = ai_client if ai_client is not None else configured_client
        try:
            yield
        finally:
            if configured_client:
                await configured_client.close()

    def snapshot(session):
        return assistant.snapshot(session, flow.snapshot(session))

    app = FastAPI(title="Padel Desk", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
            "object-src 'none'; form-action 'self'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(sqlite3.Error)
    def database_error(_request: Request, _error: sqlite3.Error):
        LOGGER.error("SQLite operation failed")
        return JSONResponse({"detail": "Хранилище временно недоступно. Повторите действие."}, status_code=503)

    @app.exception_handler(SessionCapacityError)
    def session_capacity(_request: Request, _error: SessionCapacityError):
        return JSONResponse({"detail": "Чат перегружен. Попробуйте ещё раз."}, status_code=503)

    @app.get("/")
    def index():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/api/chat")
    def read_chat(request: Request):
        cookie = request.cookies.get(COOKIE)
        with sessions.borrow(cookie, create=True) as session:
            response = JSONResponse(snapshot(session))
            if cookie != session.id:
                response.set_cookie(
                    COOKIE, session.id, httponly=True,
                    secure=request.url.scheme == "https", samesite="lax",
                )
            return response

    @app.post("/api/chat")
    def update_chat(request: Request, background: BackgroundTasks, event: Annotated[Event, Depends(read_event)]):
        with sessions.borrow(request.cookies.get(COOKIE)) as session:
            if session is None:
                raise HTTPException(409, "Сессия завершилась. Откройте главное меню заново.")
            token = request.headers.get("X-Chat-Token", "")
            if not secrets.compare_digest(token.encode(), session.token.encode()):
                raise HTTPException(403, "Обновите чат, чтобы продолжить.")
            notice = None
            try:
                if (event.kind == "consult" or (event.kind == "text" and session.section == "ai")
                        or (event.kind == "action" and event.value == "ai:retry")):
                    if assistant.start(session, event.kind, event.value, event.revision):
                        background.add_task(assistant.respond, session.id)
                elif event.kind == "action" and event.value in {"ai:confirm", "ai:edit", "ai:cancel", "ai:continue"}:
                    notice = assistant.action(session, event.value, event.revision, event.draft_id)
                else:
                    notice = flow.handle(session, event.kind, event.value, event.revision, event.draft_id)
            except FlowConflict:
                return JSONResponse(
                    {"detail": "Диалог уже изменился. Проверьте текущий шаг.", "state": snapshot(session)},
                    status_code=409,
                )
            state = snapshot(session)
            if notice:
                state["notice"] = notice
            return JSONResponse(state)

    return app


app = create_app()
