"""Non-invasive readiness diagnostics for local command-center components."""
from dataclasses import dataclass
import os
from collections.abc import Mapping

from .agents import AGENTS
from .engine import MissionEngine
from .storage import MissionStore


@dataclass(frozen=True)
class ReadinessCheck:
    name: str
    ready: bool
    required: bool
    detail: str


@dataclass(frozen=True)
class ReadinessReport:
    ready: bool
    checks: tuple[ReadinessCheck, ...]


def build_readiness_report(
    engine: MissionEngine,
    store: MissionStore,
    *,
    environ: Mapping[str, str] | None = None,
) -> ReadinessReport:
    """Check local wiring and provider configuration without making network calls."""
    if not isinstance(engine, MissionEngine):
        raise TypeError("engine must be a MissionEngine")
    if not isinstance(store, MissionStore):
        raise TypeError("store must be a MissionStore")

    environment = os.environ if environ is None else environ
    checks: list[ReadinessCheck] = []

    checks.append(ReadinessCheck(
        "agent_registry",
        len(AGENTS) == 7 and len({agent.key for agent in AGENTS}) == 7,
        True,
        f"{len(AGENTS)} unique specialist roles registered.",
    ))
    actions = engine.available_actions
    checks.append(ReadinessCheck(
        "safe_engine",
        bool(actions),
        True,
        f"{len(actions)} explicitly registered safe action(s).",
    ))

    try:
        store.count_by_status()
    except Exception as exc:
        checks.append(ReadinessCheck(
            "sqlite_store", False, True, f"SQLite check failed: {type(exc).__name__}."
        ))
    else:
        checks.append(ReadinessCheck(
            "sqlite_store", True, True, "SQLite mission history is readable."
        ))

    notion_configured = bool(environment.get("NOTION_API_KEY", "").strip())
    checks.append(ReadinessCheck(
        "notion_credentials",
        notion_configured,
        False,
        "Notion credential is configured." if notion_configured
        else "Notion sync is unavailable until NOTION_API_KEY is configured.",
    ))

    provider = environment.get("COMMAND_CENTER_MODEL_PROVIDER", "openai").strip().lower()
    if provider == "ollama":
        model_configured = bool(
            environment.get("OLLAMA_MODEL", "qwen2.5:3b").strip()
            and environment.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip()
        )
        model_detail = (
            "Ollama provider settings are configured; network availability is not checked."
            if model_configured else
            "Ollama requires a non-empty OLLAMA_MODEL and OLLAMA_BASE_URL."
        )
    elif provider == "openai":
        model_configured = bool(
            environment.get("OPENAI_API_KEY", "").strip()
            and environment.get("OPENAI_MODEL", "").strip()
        )
        model_detail = (
            "OpenAI provider settings are configured; network availability is not checked."
            if model_configured else
            "OpenAI requires OPENAI_API_KEY and OPENAI_MODEL."
        )
    else:
        model_configured = False
        model_detail = "COMMAND_CENTER_MODEL_PROVIDER must be 'ollama' or 'openai'."

    checks.append(ReadinessCheck(
        "model_provider", model_configured, False,
        f"{provider or 'unset'}: {model_detail}",
    ))

    required_ready = all(check.ready for check in checks if check.required)
    return ReadinessReport(required_ready, tuple(checks))
