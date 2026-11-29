import os

import pytest

from shoppilot.config import get_settings


@pytest.fixture(autouse=True)
def hermetic_settings(monkeypatch):
    """Unit tests never call real services, whatever .env says: no MCP server; a dummy project in CI."""
    monkeypatch.setenv("MCP_URL", "")
    monkeypatch.setenv("PROJECT_ID", os.environ.get("PROJECT_ID", "test-project"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
