import os

import pytest

from shoppilot.config import get_settings

# Set BEFORE test modules are imported: importing the MCP server builds its auth config (8B, fail-closed)
os.environ.setdefault("PROJECT_ID", "test-project")
os.environ["MCP_DEV_INSECURE"] = "true"


@pytest.fixture(autouse=True)
def hermetic_settings(monkeypatch):
    """Unit tests never call real services, whatever .env says: no MCP server, auth off unless a test turns it on."""
    monkeypatch.setenv("MCP_URL", "")
    monkeypatch.setenv("MCP_AUDIENCE", "")
    monkeypatch.setenv("MCP_IMPERSONATE", "")
    monkeypatch.setenv("RETURNS_AGENT_URL", "")
    monkeypatch.setenv("REVIEW_ACTIONS", "false")
    monkeypatch.setenv("PROJECT_ID", os.environ.get("PROJECT_ID", "test-project"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
