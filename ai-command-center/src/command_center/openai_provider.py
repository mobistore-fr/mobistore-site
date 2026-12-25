"""OpenAI Responses API adapter using runtime-only credentials."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .model_gateway import ModelRequest, ModelResponse


class OpenAIProviderError(RuntimeError):
    """Sanitized provider error that never includes request headers or secrets."""


class OpenAIResponsesProvider:
    """Call the OpenAI Responses API; credentials are read only at runtime."""

    endpoint = "https://api.openai.com/v1/responses"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: int = 60,
        max_output_tokens: int = 1200,
    ) -> None:
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model or os.getenv("OPENAI_MODEL")
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not configured")
        if not self.model or not self.model.strip():
            raise ValueError("OPENAI_MODEL is not configured")
        if (
            not isinstance(timeout_seconds, int)
            or isinstance(timeout_seconds, bool)
            or timeout_seconds < 1
        ):
            raise ValueError("timeout_seconds must be a positive integer")
        if (
            not isinstance(max_output_tokens, int)
            or isinstance(max_output_tokens, bool)
            or max_output_tokens < 1
        ):
            raise ValueError("max_output_tokens must be a positive integer")
        self.timeout_seconds = timeout_seconds
        self.max_output_tokens = max_output_tokens

    def generate(self, request: ModelRequest) -> ModelResponse:
        if not isinstance(request, ModelRequest):
            raise TypeError("request must be a ModelRequest")
        if not request.system_prompt.strip() or not request.user_prompt.strip():
            raise ValueError("model prompts cannot be empty")
        body = json.dumps({
            "model": self.model,
            "instructions": request.system_prompt,
            "input": request.user_prompt,
            "max_output_tokens": self.max_output_tokens,
        }).encode("utf-8")
        http_request = Request(
            self.endpoint,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen(http_request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise OpenAIProviderError(
                f"OpenAI Responses API returned HTTP {exc.code}"
            ) from None
        except (URLError, TimeoutError, OSError):
            raise OpenAIProviderError("OpenAI Responses API request failed") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise OpenAIProviderError("OpenAI Responses API returned invalid JSON") from None

        if not isinstance(payload, dict):
            raise OpenAIProviderError("OpenAI Responses API returned an invalid response")
        output = payload.get("output")
        if not isinstance(output, list):
            raise OpenAIProviderError("OpenAI response did not contain output items")
        text_parts: list[str] = []
        for item in output:
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            content = item.get("content")
            if not isinstance(content, list):
                continue
            for part in content:
                if (
                    isinstance(part, dict)
                    and part.get("type") == "output_text"
                    and isinstance(part.get("text"), str)
                ):
                    text_parts.append(part["text"])
        result = "".join(text_parts).strip()
        if not result:
            raise OpenAIProviderError("OpenAI response contained no output text")
        return ModelResponse(text=result, provider="openai", model=self.model)
