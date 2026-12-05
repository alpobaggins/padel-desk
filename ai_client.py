from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from dotenv import dotenv_values
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, AsyncOpenAI


BASE_URL = "https://ai.api.cloud.yandex.net/v1"
MODEL = "deepseek-v4.1-flash"


class AIError(Exception):
    pass


@dataclass(frozen=True)
class AIConfig:
    api_key: str = field(repr=False)
    folder_id: str = field(repr=False)
    model: str
    base_url: str
    temperature: float
    timeout: float

    @classmethod
    def load(cls, dotenv_path: Path):
        local = dotenv_values(dotenv_path, interpolate=False)

        def setting(name: str, default: str = "") -> str:
            return (os.environ.get(name, local.get(name)) or "").strip() or default

        key = setting("AI_STUDIO_API_KEY")
        folder = setting("AI_STUDIO_FOLDER_ID")
        if not key or not folder:
            return None
        prefix = f"gpt://{folder}/"
        model = setting("AI_STUDIO_MODEL_URI", prefix + MODEL).replace("<folder_id>", folder)
        base_url = setting("AI_STUDIO_BASE_URL", BASE_URL).rstrip("/")
        try:
            endpoint = urlsplit(base_url)
            temperature = float(setting("AI_STUDIO_TEMPERATURE", "0.4"))
            timeout = float(setting("AI_STUDIO_TIMEOUT_SECONDS", "15"))
            if not (
                re.fullmatch(r"[a-zA-Z0-9_-]+", folder)
                and re.fullmatch(re.escape(prefix) + r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)?", model)
                and endpoint.scheme == "https" and endpoint.hostname
                and not (endpoint.username or endpoint.password or endpoint.query or endpoint.fragment)
                and endpoint.port in {None, 443}
                and 0 <= temperature <= 2 and 1 <= timeout <= 30
                and key.isascii() and all(33 <= ord(char) <= 126 for char in key)
            ):
                raise ValueError
        except ValueError:
            raise AIError("configuration") from None
        return cls(key, folder, model, base_url, temperature, timeout)


class AIClient:
    def __init__(self, config: AIConfig, *, sdk: AsyncOpenAI | None = None):
        self.config = config
        self.sdk = sdk if sdk is not None else AsyncOpenAI(
            api_key=config.api_key, project=config.folder_id, base_url=config.base_url,
            default_headers={"x-data-logging-enabled": "false"},
            timeout=config.timeout, max_retries=0,
        )

    async def close(self):
        await self.sdk.close()

    async def complete(self, messages: list[dict], tools: list[dict]):
        try:
            return await self.sdk.chat.completions.create(
                model=self.config.model, messages=messages, tools=tools, tool_choice="auto",
                temperature=self.config.temperature, reasoning_effort="none",
                max_completion_tokens=750,
            )
        except APITimeoutError:
            raise AIError("timeout") from None
        except APIConnectionError:
            raise AIError("network") from None
        except APIStatusError as error:
            kind = {
                401: "authorization", 403: "authorization", 402: "quota",
                429: "quota", 408: "timeout",
            }.get(error.status_code, "provider" if error.status_code >= 500 else "request")
            raise AIError(kind) from None
        except APIError:
            raise AIError("provider") from None
