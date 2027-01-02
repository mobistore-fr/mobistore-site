import hashlib
import io
import json

from command_center.whatsapp_reply_api import WhatsAppReplyAPI
from command_center.whatsapp_reply_approvals import WhatsAppReplyApprovalService


class FakeSender:
    def __init__(self):
        self.calls = []

    def send_text(self, recipient, message):
        self.calls.append((recipient, message))
        return "wamid.api.sent"


def make_api(tmp_path):
    owner = "owner-secret-token-for-tests"
    requester = "requester-secret-token-for-tests"
    tokens = {
        "owner": hashlib.sha256(owner.encode()).hexdigest(),
        "requester": hashlib.sha256(requester.encode()).hexdigest(),
    }
    service = WhatsAppReplyApprovalService(
        tmp_path / "reply-api.sqlite3", approver_ids={"owner"}
    )
    sender = FakeSender()
    api = WhatsAppReplyAPI(
        service=service,
        token_digests=tokens,
        allowed_recipient="33612345678",
        sender=sender,
    )
    return api, owner, requester, sender


def call(api, method, path, token=None, payload=None):
    raw = b"" if payload is None else json.dumps(payload).encode()
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
    }
    if token:
        environ["HTTP_AUTHORIZATION"] = "Bearer " + token
    captured = {}

    def start_response(status, headers):
        captured["status"] = status

    body = b"".join(api(environ, start_response))
    return captured["status"], json.loads(body)


def test_reply_api_requires_authentication_and_forces_owner_recipient(tmp_path):
    api, owner, requester, sender = make_api(tmp_path)
    status, _ = call(api, "POST", "/v1/whatsapp/replies", payload={"message": "Bonjour"})
    assert status.startswith("401")

    status, result = call(
        api, "POST", "/v1/whatsapp/replies", requester,
        {"message": "Bonjour"},
    )
    assert status.startswith("201")
    assert result["reply"]["recipient"] == "33612345678"
    assert result["reply"]["status"] == "pending"
    assert sender.calls == []


def test_only_approver_can_list_or_read_pending_replies(tmp_path):
    api, owner, requester, _ = make_api(tmp_path)
    status, created = call(
        api, "POST", "/v1/whatsapp/replies", requester,
        {"message": "Message confidentiel"},
    )
    reply_id = created["reply"]["reply_id"]

    status, _ = call(api, "GET", "/v1/whatsapp/replies/pending", requester)
    assert status.startswith("403")
    status, _ = call(api, "GET", f"/v1/whatsapp/replies/{reply_id}", requester)
    assert status.startswith("404")

    status, result = call(api, "GET", "/v1/whatsapp/replies/pending", owner)
    assert status.startswith("200")
    assert result["replies"][0]["reply_id"] == reply_id


def test_dispatch_requires_decision_and_is_explicitly_one_shot(tmp_path):
    api, owner, requester, sender = make_api(tmp_path)
    _, created = call(
        api, "POST", "/v1/whatsapp/replies", requester,
        {"message": "Réponse approuvée"},
    )
    reply_id = created["reply"]["reply_id"]

    status, _ = call(api, "POST", f"/v1/whatsapp/replies/{reply_id}/dispatch", owner, {})
    assert status.startswith("409")
    assert sender.calls == []

    status, decided = call(
        api, "POST", f"/v1/whatsapp/replies/{reply_id}/decision",
        owner, {"decision": "approved"},
    )
    assert status.startswith("200")
    assert decided["reply"]["status"] == "approved"

    status, sent = call(
        api, "POST", f"/v1/whatsapp/replies/{reply_id}/dispatch", owner, {},
    )
    assert status.startswith("200")
    assert sent["reply"]["status"] == "sent"
    assert sender.calls == [("33612345678", "Réponse approuvée")]

    status, _ = call(api, "POST", f"/v1/whatsapp/replies/{reply_id}/dispatch", owner, {})
    assert status.startswith("409")
    assert len(sender.calls) == 1


def test_non_approver_cannot_approve_or_dispatch(tmp_path):
    api, owner, requester, sender = make_api(tmp_path)
    _, created = call(
        api, "POST", "/v1/whatsapp/replies", requester,
        {"message": "Bonjour"},
    )
    reply_id = created["reply"]["reply_id"]
    status, _ = call(
        api, "POST", f"/v1/whatsapp/replies/{reply_id}/decision",
        requester, {"decision": "approved"},
    )
    assert status.startswith("403")
    status, _ = call(
        api, "POST", f"/v1/whatsapp/replies/{reply_id}/dispatch",
        requester, {},
    )
    assert status.startswith("403")
    assert sender.calls == []


def test_reply_creation_rejects_client_selected_recipient(tmp_path):
    api, _, requester, sender = make_api(tmp_path)
    status, _ = call(
        api, "POST", "/v1/whatsapp/replies", requester,
        {"message": "Bonjour", "recipient": "33699999999"},
    )
    assert status.startswith("400")
    assert sender.calls == []


def test_api_rejects_malformed_approver_configuration(tmp_path):
    import pytest
    from command_center.whatsapp_reply_api import WhatsAppReplyAPI

    service = WhatsAppReplyApprovalService(
        tmp_path / "bad-config.sqlite3", approver_ids={"owner"}
    )
    with pytest.raises(ValueError, match="token_digests"):
        WhatsAppReplyAPI(
            service=service,
            token_digests={},
            allowed_recipient="33612345678",
        )
