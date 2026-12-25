import hashlib
import hmac
import io
import json

from command_center.whatsapp_webhook import WhatsAppInbox, WhatsAppWebhook


VERIFY = "test-verify-token"
SECRET = "test-app-secret"
SENDER = "33612345678"


def make_app(tmp_path):
    inbox = WhatsAppInbox(tmp_path / "inbox.sqlite3")
    return WhatsAppWebhook(
        verify_token=VERIFY,
        app_secret=SECRET,
        allowed_sender=SENDER,
        inbox=inbox,
    ), inbox


def invoke(app, *, method="POST", path="/webhooks/whatsapp", query="", payload=None, signature=None):
    body = json.dumps(payload or {}).encode("utf-8")
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
    }
    if signature is not None:
        environ["HTTP_X_HUB_SIGNATURE_256"] = signature
    result = {}

    def start_response(status, headers):
        result["status"] = status
        result["headers"] = dict(headers)

    response = b"".join(app(environ, start_response))
    result["body"] = response
    return result


def signed(body):
    return "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def message_payload(sender=SENDER, message_id="wamid.001", text="Bonjour Directeur"):
    return {
        "object": "whatsapp_business_account",
        "entry": [{
            "changes": [{
                "field": "messages",
                "value": {
                    "messages": [{
                        "from": sender,
                        "id": message_id,
                        "type": "text",
                        "text": {"body": text},
                    }]
                },
            }]
        }],
    }


def test_webhook_verification_challenge_accepts_matching_token(tmp_path):
    app, _ = make_app(tmp_path)
    result = invoke(
        app,
        method="GET",
        query=f"hub.mode=subscribe&hub.verify_token={VERIFY}&hub.challenge=challenge-123",
    )
    assert result["status"] == "200 OK"
    assert result["body"] == b"challenge-123"


def test_webhook_verification_rejects_wrong_token(tmp_path):
    app, _ = make_app(tmp_path)
    result = invoke(
        app,
        method="GET",
        query="hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=123",
    )
    assert result["status"] == "403 Forbidden"


def test_signed_message_from_allowed_sender_is_persisted(tmp_path):
    app, inbox = make_app(tmp_path)
    payload = message_payload()
    body = json.dumps(payload).encode()
    result = invoke(app, payload=payload, signature=signed(body))
    assert result["status"] == "200 OK"
    assert json.loads(result["body"]) == {"accepted": 1, "ignored": 0}
    assert inbox.save_message(
        message_id="wamid.001", sender=SENDER, message_text="Bonjour Directeur"
    ) is False


def test_invalid_signature_is_rejected_without_persisting(tmp_path):
    app, inbox = make_app(tmp_path)
    result = invoke(app, payload=message_payload(), signature="sha256=invalid")
    assert result["status"] == "401 Unauthorized"
    assert inbox.save_message(
        message_id="wamid.001", sender=SENDER, message_text="Bonjour Directeur"
    ) is True


def test_unapproved_sender_is_ignored(tmp_path):
    app, inbox = make_app(tmp_path)
    payload = message_payload(sender="33600000000")
    body = json.dumps(payload).encode()
    result = invoke(app, payload=payload, signature=signed(body))
    assert json.loads(result["body"]) == {"accepted": 0, "ignored": 1}
    assert inbox.save_message(
        message_id="wamid.002", sender=SENDER, message_text="test"
    ) is True


def test_duplicate_message_id_is_not_inserted_twice(tmp_path):
    app, inbox = make_app(tmp_path)
    payload = message_payload()
    body = json.dumps(payload).encode()
    first = invoke(app, payload=payload, signature=signed(body))
    second = invoke(app, payload=payload, signature=signed(body))
    assert json.loads(first["body"]) == {"accepted": 1, "ignored": 0}
    assert json.loads(second["body"]) == {"accepted": 0, "ignored": 1}


def test_non_text_message_is_ignored(tmp_path):
    app, _ = make_app(tmp_path)
    payload = message_payload()
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["type"] = "image"
    body = json.dumps(payload).encode()
    result = invoke(app, payload=payload, signature=signed(body))
    assert json.loads(result["body"]) == {"accepted": 0, "ignored": 1}


def test_webhook_rejects_oversized_body(tmp_path):
    app, _ = make_app(tmp_path)
    environ = {
        "REQUEST_METHOD": "POST",
        "PATH_INFO": "/webhooks/whatsapp",
        "CONTENT_LENGTH": "1000001",
        "wsgi.input": io.BytesIO(b""),
    }
    result = {}

    def start_response(status, headers):
        result["status"] = status

    app(environ, start_response)
    assert result["status"] == "413 Payload Too Large"
