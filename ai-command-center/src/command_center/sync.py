"""Read-only, paginated Notion synchronization into SQLite snapshots."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .notion_client import NotionClient
from .notion_sources import DATA_SOURCES
from .storage import MissionStore


def _fetch_all(client: NotionClient, source_id: str, *, max_pages: int = 1000) -> tuple[list[dict], bool]:
    rows: list[dict] = []
    cursor = None
    for _ in range(max_pages):
        response = client.query_data_source(
            source_id, page_size=100, start_cursor=cursor
        )
        rows.extend(response.get("results", []))
        if not response.get("has_more", False):
            return rows, False
        cursor = response.get("next_cursor")
        if not cursor:
            raise RuntimeError("Notion indicated more results but returned no next_cursor")
    return rows, True


def sync_sources(client: NotionClient, store: MissionStore) -> dict[str, int]:
    """Fetch all available pages from each configured source and persist snapshots.

    If a source exceeds max_pages, its snapshot is explicitly marked partial.
    No Notion write endpoint is called.
    """
    summary: dict[str, int] = {}
    for key, source_id in DATA_SOURCES.items():
        rows, partial = _fetch_all(client, source_id)
        payload = {
            "source": key,
            "synced_at": datetime.now(timezone.utc).isoformat(),
            "partial": partial,
            "rows": rows,
        }
        store.save(
            agent="technical",
            action="notion_read_sync",
            objective=f"Read-only Notion snapshot: {key}",
            status="partial" if partial else "completed",
            result=json.dumps(payload, ensure_ascii=False),
        )
        summary[key] = len(rows)
    return summary
