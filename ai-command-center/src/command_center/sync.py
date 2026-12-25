"""Read-only Notion synchronization into a local SQLite snapshot."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .notion_client import NotionClient
from .notion_sources import DATA_SOURCES
from .storage import MissionStore


def sync_sources(client: NotionClient, store: MissionStore) -> dict[str, int]:
    """Fetch first page from each configured source and persist a safe snapshot.

    Pagination can be added later; current result reports has_more so callers can
    detect incomplete snapshots rather than silently treating them as complete.
    """
    summary: dict[str, int] = {}
    for key, source_id in DATA_SOURCES.items():
        response = client.query_data_source(source_id, page_size=100)
        rows = response.get("results", [])
        payload = {
            "source": key,
            "synced_at": datetime.now(timezone.utc).isoformat(),
            "has_more": bool(response.get("has_more", False)),
            "next_cursor": response.get("next_cursor"),
            "rows": rows,
        }
        store.save(
            agent="technical",
            action="notion_read_sync",
            objective=f"Read-only Notion snapshot: {key}",
            status="partial" if payload["has_more"] else "completed",
            result=json.dumps(payload, ensure_ascii=False),
        )
        summary[key] = len(rows)
    return summary
