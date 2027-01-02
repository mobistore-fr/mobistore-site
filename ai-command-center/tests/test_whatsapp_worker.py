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


class FakeSender:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    def send_text(self, recipient, message):
        if self.fail:
            raise RuntimeError("private transport detail")
        self.sent.append((recipient, message))
        return "wamid.outbound"


def test_worker_can_send_opt_in_reply_only_to_configured_owner(tmp_path):
    inbox, processor = make_worker(tmp_path, "Réponse privée.")
    inbox.save_message(message_id="wamid.reply1", sender="33612345678", message_text="Bonjour")
    sender = FakeSender()
    output = io.StringIO()

    run_worker(
        inbox, processor, poll_seconds=1, max_cycles=1, output=output,
        sender=sender, reply_recipient="33612345678",
    )

    assert sender.sent == [("33612345678", "Réponse privée.")]
    event = json.loads(output.getvalue().splitlines()[1])
    assert event["reply_status"] == "sent"


def test_worker_keeps_draft_when_outbound_reply_fails(tmp_path):
    inbox, processor = make_worker(tmp_path, "Réponse conservée.")
    inbox.save_message(message_id="wamid.reply2", sender="33612345678", message_text="Bonjour")
    output = io.StringIO()

    run_worker(
        inbox, processor, poll_seconds=1, max_cycles=1, output=output,
        sender=FakeSender(fail=True), reply_recipient="33612345678",
    )

    event = json.loads(output.getvalue().splitlines()[1])
    assert event["reply_status"] == "failed"
    assert "private transport detail" not in output.getvalue()
    assert inbox.list_messages(status="processed")[0]["result"] == "Réponse conservée."


def test_worker_rejects_sender_without_recipient(tmp_path):
    inbox, processor = make_worker(tmp_path)
    with pytest.raises(ValueError, match="configured together"):
        run_worker(inbox, processor, sender=FakeSender(), max_cycles=1)
