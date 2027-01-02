import json

import pytest

from command_center.model_gateway import ModelGateway, ModelRequest
from command_center.model_providers import (
    OllamaChatProvider, OllamaProviderError, model_provider_from_environment,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_ollama_provider_calls_local_chat_api_and_extracts_response(monkeypatch):
    captured = {}
    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data)
        captured["timeout"] = timeout
        return FakeResponse({"message": {"content": "Bonjour, je suis prêt."}})
    monkeypatch.setattr("command_center.model_providers.urlopen", fake_urlopen)
    gateway = ModelGateway(OllamaChatProvider(model="qwen2.5:3b"))
    result = gateway.generate(ModelRequest("Tu es utile.", "Bonjour"))
    assert result.text == "Bonjour, je suis prêt."
    assert result.provider == "ollama"
    assert result.model == "qwen2.5:3b"
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["body"]["stream"] is False
    assert captured["body"]["messages"] == [
        {"role": "system", "content": "Tu es utile."},
        {"role": "user", "content": "Bonjour"},
    ]


def test_ollama_provider_requires_no_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("COMMAND_CENTER_MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:3b")
    provider = model_provider_from_environment()
    assert isinstance(provider, OllamaChatProvider)


def test_ollama_provider_sanitizes_unavailable_and_invalid_output(monkeypatch):
    from urllib.error import URLError
    provider = OllamaChatProvider(model="qwen2.5:3b")
    monkeypatch.setattr(
        "command_center.model_providers.urlopen",
        lambda request, timeout: (_ for _ in ()).throw(URLError("private detail")),
    )
    with pytest.raises(OllamaProviderError, match="unavailable") as error:
        provider.generate(ModelRequest("System", "User"))
    assert "private detail" not in str(error.value)
    monkeypatch.setattr(
        "command_center.model_providers.urlopen",
        lambda request, timeout: FakeResponse({"message": {"content": ""}}),
    )
    with pytest.raises(OllamaProviderError, match="no response text"):
        provider.generate(ModelRequest("System", "User"))


def test_provider_factory_rejects_unknown_provider(monkeypatch):
    monkeypatch.setenv("COMMAND_CENTER_MODEL_PROVIDER", "unknown")
    with pytest.raises(ValueError, match="ollama"):
        model_provider_from_environment()
