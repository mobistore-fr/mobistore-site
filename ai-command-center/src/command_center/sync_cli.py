"""Command-line entry point for scheduled read-only Notion synchronization."""
import json
import os
import sys

from .notion_client import NotionClient
from .storage import MissionStore
from .sync import sync_sources


def main() -> int:
    if not os.getenv("NOTION_API_KEY"):
        print("SKIPPED: NOTION_API_KEY is not configured; no sync was performed.")
        return 0
    try:
        summary = sync_sources(NotionClient(), MissionStore("data/command_center.sqlite3"))
    except Exception as exc:  # surfaced in CI logs, no credential values are printed
        print(f"ERROR: Notion sync failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
