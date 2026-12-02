from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Reads env vars (case-insensitive): PROJECT_ID -> project_id."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    project_id: str
    api_key: str = ""  # NO default on purpose: if the secret is missing, crash at startup (fail fast)
    env: str = "local"
    policies_bucket: str = ""
    llm_model: str = "gemini-3.8-flash"
    llm_location: str = "global"  # newer Gemini models are served from the global endpoint
    embedding_model: str = "gemini-embedding-2"
    mcp_url: str = ""
        # Module 8B - client side
    mcp_impersonate: str = ""  # laptop: mint ID tokens AS this service account (no key files!)
    # Module 8B - server side
    mcp_audience: str = ""  # the server's own URL = expected "aud" of ID tokens. Set -> auth ON
    mcp_delegates: str = ""  # comma-separated service accounts allowed to act for a customer
    mcp_dev_insecure: bool = False  # allow running with NO auth. Laptop only!
    # Module 9B
    returns_agent_url: str = ""  # e.g. http://localhost:8001 -> returns/refunds are delegated over A2A
    # Module 10A
    review_actions: bool = False  # true -> refunds/delegation pause for a human reviewer before they run



    @property
    def delegates(self) -> set[str]:
        return {e.strip() for e in self.mcp_delegates.split(",") if e.strip()}


    @property
    def bucket(self) -> str:
        return self.policies_bucket or f"{self.project_id}-policies"


@lru_cache  # build Settings once, reuse everywhere
def get_settings() -> Settings:
    return Settings()
