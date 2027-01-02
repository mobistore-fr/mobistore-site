"""Continuous, opt-in WhatsApp inbox worker for Director replies.

Draft generation is always local to the inbox. Sending is separately opt-in and
restricted to the single configured owner number; no business actions are run.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import threading
from typing import TextIO

from .agent_runtime import AgentRuntime
from .model_gateway import ModelGateway
from .model_providers import model_provider_from_environment
from .whatsapp_processor import WhatsAppMessageProcessor
from .whatsapp_sender import WhatsAppCloudSender
from .whatsapp_webhook import WhatsAppInbox


def build_processor_from_environment():
    database = os.environ.get("WHATSAPP_INBOX_DATABASE", "data/command_center.sqlite3")
    inbox = WhatsAppInbox(database)
    try:
        provider = model_provider_from_environment()
    except ValueError as exc:
        raise RuntimeError(
            "Configure the selected model provider; for free local inference use Ollama with OLLAMA_MODEL and a running local server"
        ) from exc
    processor = WhatsAppMessageProcessor(inbox, AgentRuntime(ModelGateway(provider)))
    auto_reply = os.getenv("WHATSAPP_AUTO_REPLY_ENABLED", "false").strip().lower() == "true"
    sender = None
    recipient = None
    if auto_reply:
        recipient = os.getenv("WHATSAPP_ALLOWED_SENDER", "").strip()
        if not recipient:
            raise RuntimeError("WHATSAPP_ALLOWED_SENDER is required when automatic replies are enabled")
        sender = WhatsAppCloudSender.from_environment()
    return inbox, processor, sender, recipient


def run_worker(
    inbox: WhatsAppInbox,
    processor: WhatsAppMessageProcessor,
    *,
    poll_seconds: int = 5,
    stale_after_seconds: int = 900,
    max_cycles: int | None = None,
    stop_event: threading.Event | None = None,
    output: TextIO | None = None,
    sender: WhatsAppCloudSender | None = None,
    reply_recipient: str | None = None,
) -> int:
    """Process pending drafts; optionally send only to the configured owner."""
    if not isinstance(inbox, WhatsAppInbox):
        raise TypeError("inbox must be a WhatsAppInbox")
    if not isinstance(processor, WhatsAppMessageProcessor):
        raise TypeError("processor must be a WhatsAppMessageProcessor")
    if processor.inbox is not inbox:
        raise ValueError("processor must use the same WhatsAppInbox")
    if (sender is None) != (reply_recipient is None):
        raise ValueError("sender and reply_recipient must be configured together")
    if sender is not None and not callable(getattr(sender, "send_text", None)):
        raise TypeError("sender must provide send_text()")
    if reply_recipient is not None and (
        not isinstance(reply_recipient, str) or not reply_recipient.isdigit()
    ):
        raise ValueError("reply_recipient must be an international number without '+'")
    if not isinstance(poll_seconds, int) or isinstance(poll_seconds, bool) or poll_seconds < 1:
        raise ValueError("poll_seconds must be a positive integer")
    if not isinstance(stale_after_seconds, int) or isinstance(stale_after_seconds, bool) or stale_after_seconds < 1:
        raise ValueError("stale_after_seconds must be a positive integer")
    if max_cycles is not None and (
        not isinstance(max_cycles, int) or isinstance(max_cycles, bool) or max_cycles < 1
    ):
        raise ValueError("max_cycles must be a positive integer or None")

    import sys
    stream = output or sys.stdout
    stop = stop_event or threading.Event()
    recovered = inbox.requeue_stale(older_than_seconds=stale_after_seconds)
    print(json.dumps({
        "event": "worker_started",
        "recovered_stale": recovered,
        "automatic_replies": sender is not None,
    }), file=stream)
    cycles = 0
    while not stop.is_set() and (max_cycles is None or cycles < max_cycles):
        result = processor.process_next()
        if result is None:
            event = {"event": "idle"}
        else:
            event = {
                "event": "message_processed",
                "message_id": result["message_id"],
                "status": result["status"],
            }
            if sender is not None and result["status"] == "processed":
                try:
                    sender.send_text(reply_recipient, result["draft"])
                    event["reply_status"] = "sent"
                except Exception:
                    # The draft remains in SQLite for manual inspection/retry.
                    event["reply_status"] = "failed"
        print(json.dumps(event, ensure_ascii=False), file=stream, flush=True)
        cycles += 1
        if max_cycles is not None and cycles >= max_cycles:
            break
        if stop.wait(poll_seconds):
            break
    print(json.dumps({"event": "worker_stopped", "cycles": cycles}), file=stream, flush=True)
    return cycles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="command-center-whatsapp-worker",
        description="Process WhatsApp inbox messages into Director drafts; owner-only replies are opt-in.",
    )
    parser.add_argument("--poll-seconds", type=int, default=5)
    parser.add_argument("--stale-after-seconds", type=int, default=900)
    args = parser.parse_args(argv)
    if args.poll_seconds < 1:
        parser.error("--poll-seconds must be at least 1")
    if args.stale_after_seconds < 1:
        parser.error("--stale-after-seconds must be at least 1")

    inbox, processor, sender, recipient = build_processor_from_environment()
    stop = threading.Event()

    def request_stop(_signum, _frame):
        stop.set()

    previous = {}
    for sig in (signal.SIGINT, signal.SIGTERM):
        previous[sig] = signal.signal(sig, request_stop)
    try:
        run_worker(
            inbox, processor, poll_seconds=args.poll_seconds,
            stale_after_seconds=args.stale_after_seconds, stop_event=stop,
            sender=sender, reply_recipient=recipient,
        )
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
