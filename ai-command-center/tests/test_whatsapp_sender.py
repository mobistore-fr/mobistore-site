import json
from urllib.error import HTTPError
from unittest.mock import patch
import pytest
from command_center.whatsapp_sender import WhatsAppCloudSender, WhatsAppSendError

def make_sender():
    return WhatsAppCloudSender(access_token="secret-test-token", phone_number_id="123456789012345", graph_api_version="v99.0")

class FakeResponse:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return json.dumps(self.payload).encode()

def test_sender_posts_text_and_returns_meta_message_id():
    response = FakeResponse({"messages": [{"id": "wamid.outbound.1"}]})
    with patch("command_center.whatsapp_sender.urlopen", return_value=response) as mocked:
        result = make_sender().send_text("33612345678", "Bonjour")
    assert result == "wamid.outbound.1"
    request = mocked.call_args.args[0]
    assert request.full_url == "https://graph.facebook.com/v99.0/123456789012345/messages"
    assert request.get_header("Authorization") == "Bearer secret-test-token"
    assert json.loads(request.data)["text"]["body"] == "Bonjour"

@pytest.mark.parametrize("recipient", ["", "+33612345678", "336 123", "123", "0123456789"])
def test_sender_rejects_invalid_recipient_without_network(recipient):
    with patch("command_center.whatsapp_sender.urlopen") as mocked:
        with pytest.raises(ValueError): make_sender().send_text(recipient, "Bonjour")
    mocked.assert_not_called()

@pytest.mark.parametrize("message", ["", "   ", "x" * 4097])
def test_sender_rejects_invalid_message_without_network(message):
    with patch("command_center.whatsapp_sender.urlopen") as mocked:
        with pytest.raises(ValueError): make_sender().send_text("33612345678", message)
    mocked.assert_not_called()

def test_sender_sanitizes_http_errors_and_does_not_expose_token():
    error = HTTPError("https://example.invalid", 401, "unauthorized", {}, None)
    with patch("command_center.whatsapp_sender.urlopen", side_effect=error):
        with pytest.raises(WhatsAppSendError) as caught: make_sender().send_text("33612345678", "Bonjour")
    assert "secret-test-token" not in str(caught.value)
    assert "401" in str(caught.value)

def test_sender_rejects_response_without_message_id():
    with patch("command_center.whatsapp_sender.urlopen", return_value=FakeResponse({"messages": []})):
        with pytest.raises(WhatsAppSendError): make_sender().send_text("33612345678", "Bonjour")

def test_sender_environment_requires_all_credentials(monkeypatch):
    for key in ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_GRAPH_API_VERSION"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="WHATSAPP_ACCESS_TOKEN"): WhatsAppCloudSender.from_environment()
