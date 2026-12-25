"""Read-only, paginated Notion synchronization into SQLite snapshots."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .notion_client import NotionClient
from .notion_sources import DATA_SOURCES
from .storage import MissionStore


def _fetch_all(
    client: NotionClient, source_id: str, *, max_pages: int = 1000
) -> tuple[list[dict], bool]:
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) or max_pages < 1:
        raise ValueError("max_pages must be a positive integer")

    rows: list[dict] = []
    cursor = None
    seen_cursors: set[str] = set()
    for _ in range(max_pages):
        response = client.query_data_source(
            source_id, page_size=100, start_cursor=cursor
        )
        if not isinstance(response, dict):
            raise TypeError("Notion query response must be an object")

        page_rows = response.get("results")
        if not isinstance(page_rows, list):
            raise TypeError("Notion query results must be a list")
        if any(not isinstance(row, dict) for row in page_rows):
            raise TypeError("Each Notion query result must be an object")
        rows.extend(page_rows)

        has_more = response.get("has_more", False)
        if not isinstance(has_more, bool):
            raise TypeError("Notion has_more must be a boolean")
        if not has_more:
            return rows, False

        next_cursor = response.get("next_cursor")
        if not isinstance(next_cursor, str) or not next_cursor.strip():
            raise RuntimeError(
                "Notion indicated more results but returned no valid next_cursor"
            )
        if next_cursor in seen_cursors or next_cursor == cursor:
            raise RuntimeError("Notion pagination cursor repeated; stopping to avoid a loop")
        seen_cursors.add(next_cursor)
        cursor = next_cursor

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
        serialized = json.dumps(payload, ensure_ascii=False)
        store.save_snapshot(
            source=key,
            synced_at=payload["synced_at"],
            partial=partial,
            row_count=len(rows),
            payload=serialized,
        )
        store.save(
            agent="technical",
            action="notion_read_sync",
            objective=f"Read-only Notion snapshot: {key}",
            status="partial" if partial else "completed",
            result=serialized,
        )
        summary[key] = len(rows)
    return summary
