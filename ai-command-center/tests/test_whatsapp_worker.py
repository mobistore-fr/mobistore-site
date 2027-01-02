import io
import json
import threading
import pytest

from command_center.agent_runtime import AgentRuntime
from command_center.model_gateway import ModelGateway, StubModelProvider
from command_center.whatsapp_processor import WhatsAppMessageProcessor
from command_center.whatsapp_webhook import WhatsAppInbox
from command_center.whatsapp_worker import run_worker


def make_worker(tmp_path, response="Brouillon du Directeur."):
    inbox = WhatsAppInbox(tmp_path / "whatsapp-worker.sqlite3")
    processor = WhatsAppMessageProcessor(
        inbox, AgentRuntime(ModelGateway(StubModelProvider(response)))
    )
    return inbox, processor


def test_worker_processes_pending_message_and_only_logs_metadata(tmp_path):
    inbox, processor = make_worker(tmp_path)
    inbox.save_message(message_id="wamid.worker1", sender="33612345678",
                       message_text="Message privé à ne pas journaliser")
    output = io.StringIO()
    cycles = run_worker(inbox, processor, poll_seconds=1, max_cycles=1, output=output)
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    assert cycles == 1
    assert lines[0]["event"] == "worker_started"
    assert lines[1] == {"event": "message_processed", "message_id": "wamid.worker1", "status": "processed"}
    assert "Message privé" not in output.getvalue()
    assert inbox.list_messages(status="processed")[0]["result"] == "Brouillon du Directeur."


def test_worker_recovers_stale_claim_before_processing(tmp_path):
    from datetime import datetime, timedelta, timezone
    import sqlite3
    inbox, processor = make_worker(tmp_path)
    inbox.save_message(message_id="wamid.stale", sender="33612345678", message_text="Relancer")
    claimed = inbox.claim_next()
    stale = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with sqlite3.connect(inbox.path) as db:
        db.execute("UPDATE whatsapp_inbox SET updated_at = ? WHERE id = ?", (stale, claimed["id"]))
    output = io.StringIO()
    run_worker(inbox, processor, poll_seconds=1, max_cycles=1, output=output)
    assert inbox.list_messages(status="processed")[0]["message_id"] == "wamid.stale"
    assert '"recovered_stale": 1' in output.getvalue()


def test_worker_wait_is_interruptible(tmp_path):
    inbox, processor = make_worker(tmp_path)
    stop = threading.Event()
    stop.set()
    output = io.StringIO()
    cycles = run_worker(inbox, processor, poll_seconds=30, stop_event=stop, output=output)
    assert cycles == 0
    assert '"event": "worker_stopped"' in output.getvalue()


@pytest.mark.parametrize("poll_seconds", [0, -1, True])
def test_worker_rejects_invalid_poll_interval(tmp_path, poll_seconds):
    inbox, processor = make_worker(tmp_path)
    with pytest.raises(ValueError, match="poll_seconds"):
        run_worker(inbox, processor, poll_seconds=poll_seconds, max_cycles=1)


def test_worker_requires_same_inbox_as_processor(tmp_path):
    inbox, processor = make_worker(tmp_path)
    other = WhatsAppInbox(tmp_path / "other.sqlite3")
    with pytest.raises(ValueError, match="same WhatsAppInbox"):
        run_worker(other, processor, max_cycles=1)


def test_worker_is_draft_only_and_never_sends_messages(tmp_path):
    inbox, processor = make_worker(tmp_path, "Réponse conservée en brouillon.")
    inbox.save_message(message_id="wamid.draftonly", sender="33612345678", message_text="Bonjour")
    output = io.StringIO()

    cycles = run_worker(inbox, processor, poll_seconds=1, max_cycles=1, output=output)

    event = json.loads(output.getvalue().splitlines()[1])
    assert cycles == 1
    assert event["status"] == "processed"
    assert "reply_status" not in event
    assert event["message_id"] == "wamid.draftonly"
    assert inbox.list_messages(status="processed")[0]["result"] == "Réponse conservée en brouillon."
