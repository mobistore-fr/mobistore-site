"""Specialist roles; not separate always-running AI processes."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Agent:
    key: str
    purpose: str

AGENTS = (
    Agent("director", "Plan missions, coordinate agents, track outcomes."),
    Agent("business", "Analyze opportunities, strategy, and operations."),
    Agent("commercial", "Research markets, suppliers, products, and sales."),
    Agent("social_media", "Research social-media business opportunities, plan channels, create content, and analyze performance."),
    Agent("technical", "Design, implement, and test software."),
    Agent("finance", "Model budgets, costs, margins, and cash flow."),
    Agent("research", "Gather and assess evidence from approved sources."),
    Agent("quality", "Check correctness, security, risks, and completion."),
)

def get_agent(key: str) -> Agent:
    for agent in AGENTS:
        if agent.key == key:
            return agent
    raise KeyError(f"Unknown agent: {key}")
