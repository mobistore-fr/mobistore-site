"""Command-line entry point for scheduled read-only Notion synchronization."""
import json
import os
import sys

from .notion_client import NotionClient
from .storage import MissionStore
from .sync import sync_sources


def _write_step_summary(message: str) -> None:
    """Append a safe, credential-free status summary in GitHub Actions."""
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as summary:
            summary.write(message.rstrip() + "\\n")


def main() -> int:
    if not os.getenv("NOTION_API_KEY"):
        message = "### Notion read-only sync\\n\\n- **Status:** skipped\\n- **Reason:** `NOTION_API_KEY` is not configured.\\n- No Notion request was made and no snapshot was produced.\\n"
        print("SKIPPED: NOTION_API_KEY is not configured; no sync was performed.")
        _write_step_summary(message)
        return 0
    try:
        summary = sync_sources(NotionClient(), MissionStore("data/command_center.sqlite3"))
    except Exception as exc:  # surfaced in CI logs, no credential values are printed
        message = f"### Notion read-only sync\\n\\n- **Status:** failed\\n- **Error type:** `{type(exc).__name__}`\\n"
        print(f"ERROR: Notion sync failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        _write_step_summary(message)
        return 1
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    total = sum(summary.values())
    _write_step_summary(
        "### Notion read-only sync\\n\\n"
        "- **Status:** completed\\n"
        f"- **Sources:** {len(summary)}\\n"
        f"- **Rows read:** {total}\\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
