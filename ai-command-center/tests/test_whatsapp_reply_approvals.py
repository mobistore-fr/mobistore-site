import pytest

from command_center.whatsapp_reply_approvals import WhatsAppReplyApprovalService


class FakeSender:
    def __init__(self, result="wamid.sent.1", error=None):
        self.result = result
        self.error = error
        self.calls = []

    def send_text(self, recipient, message):
        self.calls.append((recipient, message))
        if self.error:
            raise self.error
        return self.result


def make_service(tmp_path):
    return WhatsAppReplyApprovalService(
        tmp_path / "reply-approvals.sqlite3", approver_ids={"owner"}
    )


def test_dispatch_requires_explicit_approval_and_sends_exact_content(tmp_path):
    service = make_service(tmp_path)
    draft = service.prepare(recipient="33612345678", message="Réponse validée")
    sender = FakeSender()

    with pytest.raises(ValueError, match="not approved"):
        service.dispatch(draft["reply_id"], sender=sender, approver_id="owner")
    assert sender.calls == []

    approved = service.decide(draft["reply_id"], approver_id="owner", decision="approved")
    assert approved["status"] == "approved"
    sent = service.dispatch(draft["reply_id"], sender=sender, approver_id="owner")
    assert sent["status"] == "sent"
    assert sent["outbound_message_id"] == "wamid.sent.1"
    assert sender.calls == [("33612345678", "Réponse validée")]


def test_untrusted_identity_cannot_approve_or_dispatch(tmp_path):
    service = make_service(tmp_path)
    draft = service.prepare(recipient="33612345678", message="Bonjour")
    sender = FakeSender()

    with pytest.raises(PermissionError):
        service.decide(draft["reply_id"], approver_id="intruder", decision="approved")
    with pytest.raises(PermissionError):
        service.dispatch(draft["reply_id"], sender=sender, approver_id="intruder")
    assert sender.calls == []


def test_rejected_reply_cannot_be_dispatched(tmp_path):
    service = make_service(tmp_path)
    draft = service.prepare(recipient="33612345678", message="Bonjour")
    service.decide(draft["reply_id"], approver_id="owner", decision="rejected")
    sender = FakeSender()
    with pytest.raises(ValueError, match="not approved"):
        service.dispatch(draft["reply_id"], sender=sender, approver_id="owner")
    assert sender.calls == []


def test_ambiguous_send_failure_is_not_retryable(tmp_path):
    service = make_service(tmp_path)
    draft = service.prepare(recipient="33612345678", message="Bonjour")
    service.decide(draft["reply_id"], approver_id="owner", decision="approved")
    sender = FakeSender(error=TimeoutError("network timeout"))

    with pytest.raises(TimeoutError):
        service.dispatch(draft["reply_id"], sender=sender, approver_id="owner")
    assert service.get(draft["reply_id"])["status"] == "uncertain"
    with pytest.raises(ValueError, match="not approved"):
        service.dispatch(draft["reply_id"], sender=sender, approver_id="owner")
    assert len(sender.calls) == 1


def test_second_dispatch_is_rejected_after_success(tmp_path):
    service = make_service(tmp_path)
    draft = service.prepare(recipient="33612345678", message="Bonjour")
    service.decide(draft["reply_id"], approver_id="owner", decision="approved")
    sender = FakeSender()
    service.dispatch(draft["reply_id"], sender=sender, approver_id="owner")
    with pytest.raises(ValueError, match="not approved"):
        service.dispatch(draft["reply_id"], sender=sender, approver_id="owner")
    assert len(sender.calls) == 1


@pytest.mark.parametrize("recipient", ["+33612345678", "336 12", "123"])
def test_invalid_recipient_is_rejected_before_persistence(tmp_path, recipient):
    service = make_service(tmp_path)
    with pytest.raises(ValueError, match="recipient"):
        service.prepare(recipient=recipient, message="Bonjour")


def test_invalid_message_is_rejected(tmp_path):
    service = make_service(tmp_path)
    with pytest.raises(ValueError, match="message"):
        service.prepare(recipient="33612345678", message=" ")


def test_invalid_decision_is_rejected(tmp_path):
    service = make_service(tmp_path)
    draft = service.prepare(recipient="33612345678", message="Bonjour")
    with pytest.raises(ValueError, match="decision"):
        service.decide(draft["reply_id"], approver_id="owner", decision="send")



def test_interrupted_sending_is_reconciled_to_uncertain(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    service = make_service(tmp_path)
    draft = service.prepare(recipient="33612345678", message="Bonjour")
    service.decide(draft["reply_id"], approver_id="owner", decision="approved")
    stale = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    with sqlite3.connect(service.path) as db:
        db.execute(
            "UPDATE whatsapp_reply_approvals SET status='sending', decided_at=? WHERE reply_id=?",
            (stale, draft["reply_id"]),
        )

    assert service.reconcile_stale_sending(older_than_seconds=120) == 1
    assert service.get(draft["reply_id"])["status"] == "uncertain"


def test_source_message_id_is_unique_across_reply_approvals(tmp_path):
    import sqlite3

    service = make_service(tmp_path)
    first = service.prepare(
        recipient="33612345678",
        message="Brouillon initial",
        source_message_id="wamid.unique-source",
    )
    with pytest.raises(sqlite3.IntegrityError):
        service.prepare(
            recipient="33612345678",
            message="Brouillon dupliqué",
            source_message_id="wamid.unique-source",
        )
    assert service.get_by_source_message_id("wamid.unique-source")["reply_id"] == first["reply_id"]
