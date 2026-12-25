"""Minimal WhatsApp Cloud API outbound text sender."""
from __future__ import annotations
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

class WhatsAppSendError(RuntimeError):
    """Sanitized outbound API error."""

class WhatsAppCloudSender:
    def __init__(self, *, access_token: str, phone_number_id: str, graph_api_version: str, timeout_seconds: int = 15) -> None:
        if not isinstance(access_token, str) or not access_token.strip():
            raise ValueError("WhatsApp access token is required")
        if not isinstance(phone_number_id, str) or not re.fullmatch(r"[0-9]{5,30}", phone_number_id):
            raise ValueError("phone_number_id must contain 5 to 30 digits")
        if not isinstance(graph_api_version, str) or not re.fullmatch(r"v[0-9]+\\.[0-9]+", graph_api_version):
            raise ValueError("graph_api_version must look like vNN.N")
        if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool) or timeout_seconds < 1:
            raise ValueError("timeout_seconds must be a positive integer")
        self._access_token = access_token
        self.phone_number_id = phone_number_id
        self.graph_api_version = graph_api_version
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_environment(cls) -> "WhatsAppCloudSender":
        required = ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_GRAPH_API_VERSION")
        missing = [key for key in required if not os.environ.get(key)]
        if missing:
            raise ValueError("Missing WhatsApp sender configuration: " + ", ".join(missing))
        return cls(access_token=os.environ["WHATSAPP_ACCESS_TOKEN"], phone_number_id=os.environ["WHATSAPP_PHONE_NUMBER_ID"], graph_api_version=os.environ["WHATSAPP_GRAPH_API_VERSION"])

    def send_text(self, recipient: str, message: str) -> str:
        if not isinstance(recipient, str) or not re.fullmatch(r"[1-9][0-9]{7,14}", recipient):
            raise ValueError("recipient must be an international phone number without '+' or spaces")
        if not isinstance(message, str) or not message.strip() or len(message) > 4096:
            raise ValueError("message must contain 1 to 4096 characters")
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": recipient, "type": "text", "text": {"preview_url": False, "body": message}}
        request = Request(f"https://graph.facebook.com/{self.graph_api_version}/{self.phone_number_id}/messages", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST", headers={"Authorization": f"Bearer {self._access_token}", "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise WhatsAppSendError(f"WhatsApp Cloud API returned HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise WhatsAppSendError("WhatsApp Cloud API request failed") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise WhatsAppSendError("WhatsApp Cloud API returned invalid JSON") from None
        messages = result.get("messages") if isinstance(result, dict) else None
        message_id = messages[0].get("id") if isinstance(messages, list) and messages and isinstance(messages[0], dict) else None
        if not isinstance(message_id, str) or not message_id.strip():
            raise WhatsAppSendError("WhatsApp Cloud API response did not contain a message ID")
        return message_id
