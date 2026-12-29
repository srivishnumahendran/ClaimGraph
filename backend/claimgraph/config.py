"""Runtime configuration. Every value can be set by environment variable."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLAIMGRAPH_", extra="ignore")

    database_url: str = "postgresql://claimgraph:claimgraph@127.0.0.1:55439/claimgraph"
    db_pool_max: int = 8
    base_path: str = "/claimgraph"
    static_dir: Path = REPO / "frontend" / "dist"
    demo_dir: Path = REPO / "demo_corpus"
    cookie_secure: bool = False

    # Embeddings. "hash" is a deterministic stand-in for automated tests only.
    embedder: str = "onnx"
    model_dir: Path = REPO / "models" / "bge-small-en-v1.5"
    embed_threads: int = 2

    # Uploads and quotas
    max_upload_bytes: int = 8 * 1024 * 1024
    max_pages: int = 200
    max_chars: int = 1_500_000
    extract_timeout_s: int = 45
    extract_memory_mb: int = 512
    max_collections: int = 5
    max_versions_per_session: int = 40
    max_session_bytes: int = 40 * 1024 * 1024
    max_total_bytes: int = 2 * 1024 * 1024 * 1024
    session_ttl_days: int = 7

    # Ingestion
    job_max_attempts: int = 3
    job_lease_s: int = 90

    # Model access. The key is read from ANTHROPIC_API_KEY.
    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias="ANTHROPIC_API_KEY"
    )
    # Off until the operator turns it on. A key or server address alone starts nothing.
    ai_enabled: bool = False
    model: str = "claude-opus-5-6"
    effort: str = "low"
    llm_base_url: str = ""
    llm_provider_name: str = "Anthropic (Claude API)"
    llm_is_local: bool = False
    llm_timeout_s: float = 60
    llm_max_retries: int = 1

    # Limits per investigation
    run_max_model_calls: int = 8
    run_max_tool_calls: int = 12
    run_max_seconds: int = 150
    run_max_input_tokens: int = 90_000
    run_max_output_tokens: int = 16_000
    call_max_output_tokens: int = 6_000

    # Aggregate request limits
    session_runs_per_day: int = 5
    global_runs_per_day: int = 10
    run_workers: int = 1
    run_queue_max: int = 3

    @field_validator("base_path")
    @classmethod
    def _base(cls, v: str) -> str:
        v = "/" + v.strip("/")
        return "" if v == "/" else v

    @field_validator("anthropic_api_key")
    @classmethod
    def _blank_key(cls, v: SecretStr | None) -> SecretStr | None:
        return v if v and v.get_secret_value().strip() else None

    @property
    def llm_configured(self) -> bool:
        return self.anthropic_api_key is not None or bool(self.llm_base_url)


@lru_cache
def get_settings() -> Settings:
    return Settings()
