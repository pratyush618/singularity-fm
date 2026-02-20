"""Module for settings."""

from dotenv import load_dotenv
from pydantic_settings import BaseSettings

load_dotenv()


class Settings(BaseSettings):
  """Settings class."""

  environment: str = "dev"  # can be dev | beta | prod
  database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"  # dummy value
  celery_broker_url: str = "redis://localhost:6379/0"  # dummy value
  celery_result_backend: str = "redis://localhost:6379/0"  # dummy value
  jwt_secret: str = "dummy_value"
  rpc_base_url: str = "http://localhost:8000"  # base URL for this deployment's RPC services

  class Config:
    """Config class."""

    env_file = ".env"
    env_file_encoding = "utf-8"


# Singleton pattern to ensure only one instance of Settings is used
settings = Settings()  # type: ignore
