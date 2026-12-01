"""Google ID tokens for calling private Cloud Run services (Module 8B pattern, owned by the returns team).

Laptop: MCP_IMPERSONATE=<service account> -> your gcloud login mints tokens AS that SA (no key files).
Cloud Run: the metadata server mints them for the service's own SA.
"""
import os
from functools import lru_cache
from urllib.parse import urlsplit

import google.auth
from google.auth import impersonated_credentials
from google.auth.transport.requests import Request
from google.oauth2 import id_token


@lru_cache
def _credentials(audience: str, impersonate: str):
    if impersonate:
        source, _ = google.auth.default()
        target = impersonated_credentials.Credentials(
            source_credentials=source, target_principal=impersonate,
            target_scopes=["https://www.googleapis.com/auth/cloud-platform"])
        return impersonated_credentials.IDTokenCredentials(target, target_audience=audience, include_email=True)
    return id_token.fetch_id_token_credentials(audience, Request())


def auth_headers(url: str) -> dict[str, str]:
    impersonate = os.environ.get("MCP_IMPERSONATE", "")
    if not (url.startswith("https://") or impersonate):
        return {}  # local dev server
    parts = urlsplit(url)
    creds = _credentials(f"{parts.scheme}://{parts.netloc}", impersonate)
    if not creds.valid:
        creds.refresh(Request())
    return {"Authorization": f"Bearer {creds.token}"}
