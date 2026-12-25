from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_docker_image_runs_as_non_root_and_persists_data():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "FROM python:3.12-slim" in dockerfile
    assert "USER commandcenter" in dockerfile
    assert 'VOLUME ["/app/data"]' in dockerfile
    assert "command-center-worker" in dockerfile
    assert 'pip install --no-cache-dir ".[production]"' in dockerfile


def test_compose_service_restarts_and_uses_persistent_volume():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "restart: unless-stopped" in compose
    assert "command-center-data:/app/data" in compose
    assert "command-center-worker" in compose
    assert "secrets:" not in compose


def test_compose_passes_model_credentials_from_host_environment_only():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "OPENAI_API_KEY: ${OPENAI_API_KEY:-}" in compose
    assert "OPENAI_MODEL: ${OPENAI_MODEL:-}" in compose
    assert "test-secret" not in compose
