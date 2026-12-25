"""One-shot local worker for the durable mission queue."""
import argparse
import json

from .coordinator import MissionCoordinator
from .engine import MissionEngine
from .storage import MissionStore


def process_one(database: str, audit_log: str | None = None) -> dict:
    store = MissionStore(database)
    coordinator = MissionCoordinator(MissionEngine(audit_path=audit_log), store)
    result = coordinator.process_next()
    if result is None:
        return {"processed": False, "status": "idle", "message": "No pending mission."}
    return {
        "processed": True,
        "status": result.status,
        "message": result.message,
        "agent": result.mission_result.agent,
        "action": result.mission_result.action,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="command-center-worker",
        description="Process at most one pending mission through the safe engine.",
    )
    parser.add_argument("--database", default="data/command_center.sqlite3")
    parser.add_argument("--audit-log", default="data/audit.jsonl")
    args = parser.parse_args(argv)
    print(json.dumps(
        process_one(args.database, args.audit_log),
        ensure_ascii=False,
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
