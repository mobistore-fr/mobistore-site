"""Append-only JSONL audit log."""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

def record_event(path: str | Path, event: dict[str, Any]) -> None:
    # The timestamp is system-generated and cannot be spoofed by event data.
    entry = dict(event)
    entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
