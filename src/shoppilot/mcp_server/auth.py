"""Who is calling the MCP server? (Module 8B) - three layers, each one assumes the others might fail.

  1. Cloud Run IAM     only principals with roles/run.invoker get past Google's front door.
  2. Token verifier    the bearer token must be a Google-signed ID token minted FOR this server (aud).
  3. Delegate list     only trusted agents may say which CUSTOMER they act for (X-Customer-Id).
"""
import asyncio

from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

from shoppilot.config import get_settings
from shoppilot.logs import log

_http = google_requests.Request()


class GoogleIdTokenVerifier:
    """Plugs into the MCP SDK: it calls verify_token() for every request, None -> HTTP 401."""

    def __init__(self, audience: str):
        self.audience = audience

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            # checks: Google signature, not expired, issuer = accounts.google.com, aud = THIS server
            claims = await asyncio.to_thread(id_token.verify_oauth2_token, token, _http, self.audience)
        except (ValueError, GoogleAuthError) as e:
            log("WARNING", "mcp auth rejected", reason=str(e)[:150])
            return None
        if not (claims.get("email") and claims.get("email_verified")):
            log("WARNING", "mcp auth rejected", reason="token has no verified email")
            return None
        return AccessToken(token=token, client_id=claims["email"], scopes=[], expires_at=claims["exp"],
                           resource=self.audience, subject=claims["sub"])


def auth_kwargs() -> dict:
    """FAIL CLOSED: no auth config -> the server refuses to start (unless you explicitly say 'dev laptop')."""
    s = get_settings()
    if s.mcp_audience:
        return {
            "auth": AuthSettings(issuer_url="https://accounts.google.com", resource_server_url=s.mcp_audience,
                                 validate_token_resource=True),
            "token_verifier": GoogleIdTokenVerifier(s.mcp_audience),
        }
    if s.mcp_dev_insecure:
        log("WARNING", "MCP server running WITHOUT authentication - laptop only!")
        return {}
    raise RuntimeError("Refusing to start without auth: set MCP_AUDIENCE (Cloud Run) or MCP_DEV_INSECURE=true (laptop only)")


def trusted_customer(claimed: str | None, caller: AccessToken | None) -> str | None:
    """X-Customer-Id is just a claim. Believe it only from a verified, allow-listed agent."""
    s = get_settings()
    if not claimed or not s.mcp_audience:  # dev mode (auth off): 8A behaviour
        return claimed
    if caller and caller.client_id in s.delegates:
        return claimed
    log("WARNING", "ignored X-Customer-Id from a caller that may not act for customers",
        caller=caller.client_id if caller else None, claimed=claimed)
    return None
