"""Provider-neutral model gateway contracts with a deterministic test adapter.

No network client or API credential is bundled here. Real providers must be
added explicitly and configured outside the repository.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ModelRequest:
    system_prompt: str
    user_prompt: str


@dataclass(frozen=True)
class ModelResponse:
    text: str
    provider: str
    model: str


class ModelProvider(Protocol):
    def generate(self, request: ModelRequest) -> ModelResponse:
        """Generate one response using a configured model provider."""


class StubModelProvider:
    """Deterministic adapter for tests and local integration development."""

    def __init__(self, response_text: str = "Stub response") -> None:
        if not isinstance(response_text, str) or not response_text.strip():
            raise ValueError("response_text must be a non-empty string")
        self._response_text = response_text

    def generate(self, request: ModelRequest) -> ModelResponse:
        _validate_request(request)
        return ModelResponse(
            text=self._response_text,
            provider="stub",
            model="deterministic",
        )


class ModelGateway:
    """Validate provider input/output at the boundary."""

    def __init__(self, provider: ModelProvider) -> None:
        if not callable(getattr(provider, "generate", None)):
            raise TypeError("provider must implement generate(request)")
        self.provider = provider

    def generate(self, request: ModelRequest) -> ModelResponse:
        _validate_request(request)
        response = self.provider.generate(request)
        if not isinstance(response, ModelResponse):
            raise TypeError("provider must return a ModelResponse")
        for field_name in ("text", "provider", "model"):
            value = getattr(response, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"ModelResponse {field_name} must be a non-empty string")
        return response


def _validate_request(request: ModelRequest) -> None:
    if not isinstance(request, ModelRequest):
        raise TypeError("request must be a ModelRequest")
    for field_name in ("system_prompt", "user_prompt"):
        value = getattr(request, field_name)
        if not isinstance(value, str):
            raise TypeError(f"ModelRequest {field_name} must be a string")
        if not value.strip():
            raise ValueError(f"ModelRequest {field_name} cannot be empty")
