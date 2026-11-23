import json
import pytest
import httpx
from app.llm_client import (LLMClient, LLMSettings, LLMDisabled,
    LLMConfigurationError, LLMServiceError, LLMResponseError)


def settings(**overrides):
    values = dict(enabled=True, provider="gigachat", credentials="TEST_BASIC", model="GigaChat-2")
    values.update(overrides)
    return LLMSettings(**values)


def mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_disabled():
    with pytest.raises(LLMDisabled):
        LLMClient(settings(enabled=False)).chat([{"role": "user", "content": "Hi"}])


def test_missing_credentials():
    with pytest.raises(LLMConfigurationError):
        LLMClient(settings(credentials="")).chat([{"role": "user", "content": "Hi"}])


def test_auth_and_chat():
    calls = []
    def handler(request):
        calls.append(request)
        if request.url.path.endswith("/oauth"):
            assert request.headers["authorization"] == "Basic TEST_BASIC"
            assert request.headers["rquid"]
            assert b"scope=GIGACHAT_API_PERS" in request.content
            return httpx.Response(200, json={"access_token": "TEMP"})
        assert request.headers["authorization"] == "Bearer TEMP"
        assert json.loads(request.content)["model"] == "GigaChat-2"
        return httpx.Response(200, json={"choices": [{"message": {"content": "Готово"}}]})
    with mock_client(handler) as http:
        client = LLMClient(settings(), http)
        assert client.chat([{"role": "user", "content": "Привет"}]) == "Готово"
        assert client.chat([{"role": "user", "content": "Привет"}]) == "Готово"
    assert len([x for x in calls if x.url.path.endswith("/oauth")]) == 1


def test_generic_provider_without_oauth():
    def handler(request):
        assert request.headers["authorization"] == "Bearer key"
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})
    with mock_client(handler) as http:
        client = LLMClient(settings(provider="openai_compatible", api_key="key"), http)
        assert client.chat([{"role": "user", "content": "Hi"}]) == "OK"


def test_rate_limit():
    def handler(request):
        return httpx.Response(429)
    with mock_client(handler) as http:
        with pytest.raises(LLMServiceError, match="429"):
            LLMClient(settings(provider="openai_compatible", api_key="key"), http).chat([{"role": "user", "content": "Hi"}])


def test_bad_json():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": "не JSON"}}]})
    with mock_client(handler) as http:
        with pytest.raises(LLMResponseError, match="JSON"):
            LLMClient(settings(provider="openai_compatible", api_key="key"), http).chat_json([{"role": "user", "content": "Hi"}])


def test_valid_json():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]})
    with mock_client(handler) as http:
        assert LLMClient(settings(provider="openai_compatible", api_key="key"), http).chat_json([{"role": "user", "content": "Hi"}]) == {"ok": True}


def test_invalid_messages():
    with pytest.raises(ValueError):
        LLMClient(settings(provider="openai_compatible", api_key="key")).chat([{"role": "system", "content": ""}])


def test_unexpected_response():
    def handler(request):
        return httpx.Response(200, json={"unexpected": True})
    with mock_client(handler) as http:
        with pytest.raises(LLMResponseError):
            LLMClient(settings(provider="openai_compatible", api_key="key"), http).chat([{"role": "user", "content": "Hi"}])
