"""Permission policy for actions proposed by agents."""
from enum import StrEnum

class RiskLevel(StrEnum):
    LOW = "low"
    SENSITIVE = "sensitive"

SENSITIVE_ACTIONS = frozenset({"send_external_email", "make_purchase", "publish_listing", "delete_data", "change_account_access", "accept_contract"})

def classify_action(action: str) -> RiskLevel:
    return RiskLevel.SENSITIVE if action in SENSITIVE_ACTIONS else RiskLevel.LOW

def is_authorized(action: str, *, approved: bool = False) -> bool:
    return classify_action(action) is RiskLevel.LOW or approved
