"""Default-deny permission policy for actions proposed by agents."""
from enum import StrEnum


class RiskLevel(StrEnum):
    LOW = "low"
    SENSITIVE = "sensitive"


# Only explicitly reviewed internal actions are low-risk. Unknown actions are
# sensitive by default so a new handler cannot silently bypass the policy.
SAFE_ACTIONS = frozenset({"prepare_report", "notion_read_sync"})
SENSITIVE_ACTIONS = frozenset({
    "send_external_email",
    "make_purchase",
    "publish_listing",
    "delete_data",
    "change_account_access",
    "accept_contract",
})


def classify_action(action: str) -> RiskLevel:
    return RiskLevel.LOW if action in SAFE_ACTIONS else RiskLevel.SENSITIVE


def is_authorized(action: str, *, approved: bool = False) -> bool:
    return classify_action(action) is RiskLevel.LOW or approved
