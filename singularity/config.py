"""Module for settings."""

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Settings(BaseSettings):
    """Settings class."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "dev"  # can be dev | beta | prod
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"  # dummy value
    celery_broker_url: str = "redis://localhost:6379/0"  # dummy value
    celery_result_backend: str = "redis://localhost:6379/0"  # dummy value
    jwt_secret: str = "dummy_value"

    # ── RPC ──
    rpc_base_url: str = "http://localhost:8000"  # base URL remote callers use to reach this deployment
    rpc_timeout: float = 30.0  # timeout (seconds) for outbound remote RPC calls
    rpc_heartbeat_interval: int = 30  # how often to refresh Redis registration
    rpc_spec_ttl: int = 60  # TTL on published specs; must exceed the heartbeat interval
    rpc_api_key: str = ""  # key sent as X-API-Key on outbound RPC calls
    rpc_api_keys: str = ""  # comma-separated keys accepted on inbound calls (defaults to rpc_api_key)
    rpc_require_api_key: bool = False  # reject inbound RPC requests without a valid X-API-Key

    # MongoDB (requires the [mongo] extra). Both None by default — opt-in.
    mongo_url: str | None = None  # e.g. mongodb://localhost:27017
    mongo_db_name: str | None = None  # database name

    @property
    def accepted_rpc_api_keys(self) -> frozenset[str]:
        """Keys accepted on inbound RPC requests, falling back to this node's own key."""
        raw = self.rpc_api_keys or self.rpc_api_key
        return frozenset(key.strip() for key in raw.split(",") if key.strip())


_settings: Settings | None = None


def configure(s: Settings) -> None:
    """Set the global settings instance. Call once at app startup."""
    global _settings
    _settings = s


def get_settings() -> Settings:
    """Get the global settings instance. Auto-creates from env if not configured."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


# Backward compat — eagerly created singleton
settings = get_settings()
