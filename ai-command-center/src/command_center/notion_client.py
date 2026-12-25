"""Minimal Notion REST client; read-only by default.

Set NOTION_API_KEY in the runtime environment or secret store. Never commit it.
The connected ChatGPT Notion connector is separate from this API credential.
"""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class NotionAPIError(RuntimeError):
    pass


class NotionClient:
    def __init__(self, token: str | None = None,
                 version: str | None = None) -> None:
        self.token = token or os.getenv("NOTION_API_KEY")
        self.version = version or os.getenv("NOTION_API_VERSION", "2022-06-28")
        if not self.token:
            raise ValueError("NOTION_API_KEY is not configured")

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(
            "https://api.notion.com/v1" + path,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Notion-Version": self.version,
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise NotionAPIError(f"Notion API returned HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError) as exc:
            raise NotionAPIError(f"Notion API request failed: {exc}") from exc

    def query_data_source(self, data_source_id: str, *,
                          page_size: int = 50,
                          start_cursor: str | None = None) -> dict:
        if not 1 <= page_size <= 100:
            raise ValueError("page_size must be between 1 and 100")
        payload: dict = {"page_size": page_size}
        if start_cursor:
            payload["start_cursor"] = start_cursor
        return self._request(
            "POST", f"/data_sources/{data_source_id}/query", payload
        )
