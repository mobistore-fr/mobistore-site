import json
from urllib.error import HTTPError

import pytest

from command_center.model_gateway import ModelGateway, ModelRequest
from command_center.openai_provider import (
    OpenAIProviderError,
    OpenAIResponsesProvider,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_openai_responses_provider_uses_runtime_config_and_extracts_text(monkeypatch):
    captured = {}
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["body"] = json.loads(request.data)
        captured["timeout"] = timeout
        return FakeResponse({
            "output": [
                {"type": "reasoning", "summary": []},
                {"type": "message", "content": [
                    {"type": "output_text", "text": "Hello "},
                    {"type": "output_text", "text": "world"},
                ]},
            ]
        })

    monkeypatch.setattr("command_center.openai_provider.urlopen", fake_urlopen)
    gateway = ModelGateway(OpenAIResponsesProvider())
    result = gateway.generate(ModelRequest("System", "User"))

    assert result.text == "Hello world"
    assert result.provider == "openai"
    assert result.model == "test-model"
    assert captured["url"] == "https://api.openai.com/v1/responses"
    assert captured["authorization"] == "Bearer test-secret"
    assert captured["body"] == {
        "model": "test-model", "instructions": "System", "input": "User",
        "max_output_tokens": 1200,
    }


def test_openai_provider_requires_key_and_model(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        OpenAIResponsesProvider()
    with pytest.raises(ValueError, match="OPENAI_MODEL"):
        OpenAIResponsesProvider(api_key="secret")


def test_openai_provider_sanitizes_http_errors(monkeypatch):
    secret = "never-print-this"
    provider = OpenAIResponsesProvider(api_key=secret, model="test-model")

    def fail(request, timeout):
        raise HTTPError(request.full_url, 401, secret, {}, None)

    monkeypatch.setattr("command_center.openai_provider.urlopen", fail)
    with pytest.raises(OpenAIProviderError) as error:
        provider.generate(ModelRequest("System", "User"))
    assert secret not in str(error.value)


def test_openai_provider_rejects_missing_output_text(monkeypatch):
    provider = OpenAIResponsesProvider(api_key="secret", model="test-model")
    monkeypatch.setattr(
        "command_center.openai_provider.urlopen",
        lambda request, timeout: FakeResponse({"output": []}),
    )
    with pytest.raises(OpenAIProviderError, match="no output text"):
        provider.generate(ModelRequest("System", "User"))


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_openai_provider_rejects_invalid_output_token_limit(limit):
    with pytest.raises(ValueError, match="max_output_tokens"):
        OpenAIResponsesProvider(
            api_key="secret", model="test-model", max_output_tokens=limit
        )
