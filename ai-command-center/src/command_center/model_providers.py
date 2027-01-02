"""Local Ollama chat provider. No API key or paid cloud service is required."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .model_gateway import ModelRequest, ModelResponse


class OllamaProviderError(RuntimeError):
    """Sanitized local model error."""


class OllamaChatProvider:
    """Call an Ollama server on the local machine or trusted private network."""

    def __init__(
        self, *, model: str | None = None,
        base_url: str | None = None, timeout_seconds: int = 120,
    ) -> None:
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
        self.base_url = (base_url or os.getenv(
            "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
        )).rstrip("/")
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("OLLAMA_MODEL must be a non-empty string")
        if not isinstance(self.base_url, str) or not self.base_url.startswith(("http://", "https://")):
            raise ValueError("OLLAMA_BASE_URL must be an HTTP(S) URL")
        if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool) or timeout_seconds < 1:
            raise ValueError("timeout_seconds must be a positive integer")
        self.timeout_seconds = timeout_seconds

    def generate(self, request: ModelRequest) -> ModelResponse:
        if not isinstance(request, ModelRequest):
            raise TypeError("request must be a ModelRequest")
        if not request.system_prompt.strip() or not request.user_prompt.strip():
            raise ValueError("model prompts cannot be empty")
        body = json.dumps({
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }).encode("utf-8")
        http_request = Request(
            self.base_url + "/api/chat", data=body, method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(http_request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise OllamaProviderError(f"Ollama returned HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise OllamaProviderError("Ollama is unavailable; check that it is running locally") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise OllamaProviderError("Ollama returned invalid JSON") from None
        message = payload.get("message") if isinstance(payload, dict) else None
        result = message.get("content") if isinstance(message, dict) else None
        if not isinstance(result, str) or not result.strip():
            raise OllamaProviderError("Ollama returned no response text")
        return ModelResponse(text=result.strip(), provider="ollama", model=self.model)


def model_provider_from_environment():
    """Build the selected provider; defaults to OpenAI for backward compatibility."""
    selected = os.getenv("COMMAND_CENTER_MODEL_PROVIDER", "openai").strip().lower()
    if selected == "ollama":
        return OllamaChatProvider()
    if selected == "openai":
        from .openai_provider import OpenAIResponsesProvider
        return OpenAIResponsesProvider()
    raise ValueError("COMMAND_CENTER_MODEL_PROVIDER must be 'ollama' or 'openai'")
