"""Default-deny action and agent permission policy."""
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

# Role-level allowlist: low-risk classification alone is not sufficient.
# Every new agent/action pair must be explicitly reviewed here.
AGENT_ACTIONS = {
    "director": frozenset({"prepare_report", "notion_read_sync", "send_external_email", "make_purchase", "publish_listing", "delete_data", "change_account_access", "accept_contract"}),
    "business": frozenset({"prepare_report"}),
    "commercial": frozenset({"prepare_report", "make_purchase", "publish_listing"}),
    "technical": frozenset({"prepare_report", "delete_data"}),
    "finance": frozenset({"prepare_report", "make_purchase", "accept_contract"}),
    "research": frozenset({"prepare_report", "notion_read_sync"}),
    "quality": frozenset({"prepare_report", "notion_read_sync"}),
}


def classify_action(action: str) -> RiskLevel:
    return RiskLevel.LOW if action in SAFE_ACTIONS else RiskLevel.SENSITIVE


def is_authorized(action: str, *, approved: bool = False) -> bool:
    return classify_action(action) is RiskLevel.LOW or approved


def is_agent_assigned(agent: str, action: str) -> bool:
    """Return whether the role is assigned this capability, regardless of risk."""
    if not isinstance(agent, str) or not isinstance(action, str):
        return False
    return action in AGENT_ACTIONS.get(agent, frozenset())


def is_agent_authorized(agent: str, action: str, *, approved: bool = False) -> bool:
    """Require both role permission and action-level approval."""
    return is_agent_assigned(agent, action) and is_authorized(action, approved=approved)
