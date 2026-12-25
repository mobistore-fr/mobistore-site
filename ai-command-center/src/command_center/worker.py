"""One-shot or polling worker for the durable mission queue."""
import argparse
import json
import time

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


def run_polling(
    database: str,
    audit_log: str | None,
    *,
    poll_seconds: int,
    max_cycles: int | None = None,
) -> int:
    """Poll until interrupted; max_cycles exists for deterministic tests."""
    if not isinstance(poll_seconds, int) or isinstance(poll_seconds, bool) or poll_seconds < 1:
        raise ValueError("poll_seconds must be a positive integer")
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        outcome = process_one(database, audit_log)
        print(json.dumps(outcome, ensure_ascii=False))
        cycles += 1
        if max_cycles is None or cycles < max_cycles:
            time.sleep(poll_seconds)
    return cycles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="command-center-worker",
        description="Process pending missions through the safe engine.",
    )
    parser.add_argument("--database", default="data/command_center.sqlite3")
    parser.add_argument("--audit-log", default="data/audit.jsonl")
    parser.add_argument(
        "--poll-seconds",
        type=int,
        default=0,
        help="Poll continuously at this interval; 0 processes at most one mission.",
    )
    args = parser.parse_args(argv)
    if args.poll_seconds < 0:
        parser.error("--poll-seconds cannot be negative")
    if args.poll_seconds:
        try:
            run_polling(args.database, args.audit_log, poll_seconds=args.poll_seconds)
        except KeyboardInterrupt:
            return 0
    else:
        print(json.dumps(
            process_one(args.database, args.audit_log),
            ensure_ascii=False,
            indent=2,
        ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
