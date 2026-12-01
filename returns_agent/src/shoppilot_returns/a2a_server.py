"""Returns agent as an A2A server (Module 9B): other agents DISCOVER it (agent card) and DELEGATE tasks to it.

  dev:  RETURNS_DEV_INSECURE=true uv run uvicorn shoppilot_returns.a2a_server:app --port 8001
  card: curl localhost:8001/.well-known/agent-card.json

Identity: ADK runs an A2A request as user_id = the AUTHENTICATED principal (else an anonymous A2A_USER_<ctx>).
We authenticate the CALLING AGENT and, only for allow-listed callers, accept its X-Customer-Id
as that principal -> session.user_id = C-7 -> MCP X-Customer-Id: C-7 (same chain of trust as 8B).
"""
import asyncio
import logging
import os
from urllib.parse import urlsplit

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from starlette.authentication import AuthCredentials, AuthenticationBackend, AuthenticationError, SimpleUser
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse

from shoppilot_returns.agent import root_agent

log = logging.getLogger("shoppilot_returns.a2a")

PUBLIC_URL = os.environ.get("RETURNS_PUBLIC_URL", "http://localhost:8001")  # what the agent card advertises
AUDIENCE = os.environ.get("RETURNS_AUDIENCE", "")  # set (Cloud Run) -> Google ID tokens required
DELEGATES = {e.strip() for e in os.environ.get("RETURNS_DELEGATES", "").split(",") if e.strip()}
DEV_INSECURE = os.environ.get("RETURNS_DEV_INSECURE", "").lower() == "true"
_http = google_requests.Request()


class CallerAuth(AuthenticationBackend):
    """Runs before every request. Returns the CUSTOMER as the authenticated user, or nobody."""

    async def authenticate(self, conn: HTTPConnection):
        if conn.url.path.endswith("/.well-known/agent-card.json"):
            return None  # discovery is fine without a customer (Cloud Run IAM still guards it in prod)
        if AUDIENCE:
            token = conn.headers.get("authorization", "").removeprefix("Bearer ").strip()
            try:
                claims = await asyncio.to_thread(id_token.verify_oauth2_token, token, _http, AUDIENCE)
            except (ValueError, GoogleAuthError) as e:
                raise AuthenticationError(f"invalid token: {e}") from e
            caller = claims.get("email")
            if caller not in DELEGATES:
                raise AuthenticationError(f"{caller} may not delegate to the returns agent")
        elif not DEV_INSECURE:
            raise AuthenticationError("server misconfigured: no RETURNS_AUDIENCE")
        customer = conn.headers.get("x-customer-id")
        if not customer:
            raise AuthenticationError("X-Customer-Id required")
        return AuthCredentials(["customer"]), SimpleUser(customer)


def _reject(conn: HTTPConnection, exc: Exception) -> JSONResponse:
    log.warning("a2a auth rejected: %s", exc)
    return JSONResponse({"error": "unauthorized"}, status_code=401)


if not (AUDIENCE or DEV_INSECURE):  # fail closed at startup, like the MCP server
    raise RuntimeError("Refusing to start: set RETURNS_AUDIENCE (Cloud Run) or RETURNS_DEV_INSECURE=true (laptop)")

_url = urlsplit(PUBLIC_URL)
app = to_a2a(root_agent, host=_url.hostname, port=_url.port or (443 if _url.scheme == "https" else 80),
             protocol=_url.scheme)
app.add_middleware(AuthenticationMiddleware, backend=CallerAuth(), on_error=_reject)
