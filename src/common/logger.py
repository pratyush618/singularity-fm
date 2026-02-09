import sys

from loguru import logger

from config.settings import settings

env = settings.environment

# Remove default handler to configure custom log levels
logger.remove()

# Configure logging based on environment
if env == "prod":
  # Production: console only with INFO level
  logger.add(sys.stderr, level="INFO")
elif env == "beta":
  # Beta: console only with DEBUG level
  logger.add(sys.stderr, level="DEBUG")
else:
  # Dev: console with DEBUG + file logging
  logger.add(sys.stderr, level="DEBUG")
  logger.add("logs/app.log", rotation="10 MB", level="DEBUG")

log = logger
