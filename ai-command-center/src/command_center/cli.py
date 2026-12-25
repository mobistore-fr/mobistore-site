"""Command-line status interface for local command-center operations."""
import argparse
import json
from dataclasses import asdict

from .dashboard import build_snapshot
from .engine import MissionEngine
from .readiness import build_readiness_report
from .storage import MissionStore


def build_status_payload(database_path: str) -> dict:
    store = MissionStore(database_path)
    readiness = build_readiness_report(MissionEngine(), store)
    snapshot = build_snapshot(store)
    return {
        "ready": readiness.ready,
        "checks": [asdict(check) for check in readiness.checks],
        "metrics": {
            "total_runs": snapshot.total_runs,
            "completed_runs": snapshot.completed_runs,
            "blocked_runs": snapshot.blocked_runs,
            "failed_runs": snapshot.failed_runs,
            "pending_queue_items": snapshot.pending_queue_items,
            "running_queue_items": snapshot.running_queue_items,
        },
        "notion_sources": {
            name: {
                "synced_at": item["synced_at"],
                "partial": bool(item["partial"]),
                "row_count": item["row_count"],
            }
            for name, item in snapshot.notion_snapshots.items()
        },
        "recent_runs": list(snapshot.recent_runs),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="command-center-status",
        description="Show local command-center readiness and mission history.",
    )
    parser.add_argument(
        "--database",
        default="data/command_center.sqlite3",
        help="SQLite database path (default: data/command_center.sqlite3)",
    )
    args = parser.parse_args(argv)
    print(json.dumps(build_status_payload(args.database), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
