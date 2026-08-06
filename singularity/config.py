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
  rpc_base_url: str = "http://localhost:8000"  # base URL for this deployment's RPC services
  # MongoDB (requires the [mongo] extra). Both None by default — opt-in.
  mongo_url: str | None = None  # e.g. mongodb://localhost:27017
  mongo_db_name: str | None = None  # database name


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
