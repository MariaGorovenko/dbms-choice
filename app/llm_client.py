"""LLM transport. No API calls on import; no database or ranking side effects."""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx


class LLMError(Exception):
    """Safe public error; credentials and raw provider responses are never included."""


class LLMDisabled(LLMError):
    pass


class LLMConfigurationError(LLMError):
    pass


class LLMServiceError(LLMError):
    pass


class LLMResponseError(LLMError):
    pass


@dataclass(frozen=True)
class LLMSettings:
    enabled: bool = False
    provider: str = "gigachat"
    model: str = "GigaChat-2"
    credentials: str = ""
    scope: str = "GIGACHAT_API_PERS"
    base_url: str = "https://api.giga.chat/v1"
    oauth_url: str = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    api_key: str = ""
    timeout: float = 30.0
    ca_bundle: str | None = None

    @classmethod
    def from_env(cls) -> "LLMSettings":
        enabled = os.getenv("LLM_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
        try:
            timeout = float(os.getenv("LLM_TIMEOUT", "30"))
        except ValueError as exc:
            raise LLMConfigurationError("LLM_TIMEOUT должен быть числом") from exc
        if not 1 <= timeout <= 120:
            raise LLMConfigurationError("LLM_TIMEOUT должен быть от 1 до 120 секунд")
        return cls(
            enabled=enabled,
            provider=os.getenv("LLM_PROVIDER", "gigachat").strip().lower(),
            model=os.getenv("LLM_MODEL", "GigaChat-2"),
            credentials=os.getenv("GIGACHAT_CREDENTIALS", ""),
            scope=os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS"),
            base_url=os.getenv("LLM_BASE_URL", "https://api.giga.chat/v1").rstrip("/"),
            oauth_url=os.getenv("GIGACHAT_OAUTH_URL", "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"),
            api_key=os.getenv("LLM_API_KEY", ""),
            timeout=timeout,
            ca_bundle=os.getenv("LLM_CA_BUNDLE") or None,
        )

    def validate(self) -> None:
        if not self.enabled:
            raise LLMDisabled("LLM отключена (LLM_ENABLED=false)")
        if self.provider not in {"gigachat", "openai_compatible"}:
            raise LLMConfigurationError("Неизвестный LLM_PROVIDER")
        if not self.model.strip() or not self.base_url.startswith("https://"):
            raise LLMConfigurationError("Укажите LLM_MODEL и HTTPS LLM_BASE_URL")
        if self.provider == "gigachat":
            if not self.credentials:
                raise LLMConfigurationError("Укажите GIGACHAT_CREDENTIALS")
            if self.scope not in {"GIGACHAT_API_PERS", "GIGACHAT_API_B2B", "GIGACHAT_API_CORP"}:
                raise LLMConfigurationError("Некорректный GIGACHAT_SCOPE")
            if not self.oauth_url.startswith("https://"):
                raise LLMConfigurationError("GIGACHAT_OAUTH_URL должен использовать HTTPS")
        elif not self.api_key:
            raise LLMConfigurationError("Укажите LLM_API_KEY")


class LLMClient:
    def __init__(self, settings: LLMSettings | None = None, http_client: httpx.Client | None = None):
        self.settings = settings or LLMSettings.from_env()
        self._http = http_client
        self._token: str | None = None
        self._expires_at: float = 0.0

    def _request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            if self._http is None:
                with httpx.Client(timeout=self.settings.timeout, verify=self.settings.ca_bundle or True) as client:
                    response = client.request(method, url, **kwargs)
            else:
                response = self._http.request(method, url, **kwargs)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("Expected object")
            return data
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                raise LLMServiceError("Ошибка авторизации LLM (HTTP 401)") from None
            if status == 429:
                raise LLMServiceError("Лимит запросов LLM (HTTP 429)") from None
            raise LLMServiceError(f"Ошибка сервиса LLM (HTTP {status})") from None
        except (httpx.RequestError, ValueError) as exc:
            raise LLMServiceError("Не удалось связаться с LLM или прочитать ответ. Проверьте сеть и сертификаты") from None

    def _bearer(self) -> str:
        if self.settings.provider == "openai_compatible":
            return self.settings.api_key
        if self._token and time.monotonic() < self._expires_at:
            return self._token
        data = self._request(
            "POST", self.settings.oauth_url,
            headers={"Authorization": f"Basic {self.settings.credentials}", "RqUID": str(uuid.uuid4()), "Accept": "application/json"},
            data={"scope": self.settings.scope},
        )
        token = data.get("access_token")
        if not isinstance(token, str) or not token:
            raise LLMResponseError("Сервис авторизации не вернул access_token")
        self._token = token
        self._expires_at = time.monotonic() + 25 * 60  # conservative TTL (<30 minutes)
        return token

    def chat(self, messages: list[dict[str, str]], *, temperature: float = 0.2) -> str:
        self.settings.validate()
        if not messages or len(messages) > 30:
            raise ValueError("Ожидается от 1 до 30 сообщений")
        for item in messages:
            if (not isinstance(item, dict) or item.get("role") not in {"system", "user", "assistant"}
                or not isinstance(item.get("content"), str) or not item["content"].strip()
                or len(item["content"]) > 12000):
                raise ValueError("Некорректное сообщение")
        if not 0 <= temperature <= 1:
            raise ValueError("temperature должен быть от 0 до 1")
        data = self._request(
            "POST", f"{self.settings.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._bearer()}", "Content-Type": "application/json"},
            json={"model": self.settings.model, "messages": messages, "temperature": temperature, "stream": False},
        )
        try:
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty")
            return content
        except (KeyError, IndexError, TypeError, ValueError):
            raise LLMResponseError("LLM вернула ответ неожиданного формата") from None

    def chat_json(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        """Parse JSON object; task-specific schema validation belongs to task 4."""
        content = self.chat(messages)
        try:
            value = json.loads(content)
        except json.JSONDecodeError:
            raise LLMResponseError("LLM вернула невалидный JSON") from None
        if not isinstance(value, dict):
            raise LLMResponseError("Ожидался JSON-объект")
        return value
