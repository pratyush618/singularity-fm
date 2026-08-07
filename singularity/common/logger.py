import sys

from loguru import logger

_configured = False


def _configure_logger() -> None:
    global _configured
    if _configured:
        return
    _configured = True

    from singularity.config import get_settings

    env = get_settings().environment

    logger.remove()
    if env == "prod":
        logger.add(sys.stderr, level="INFO")
    elif env == "beta":
        logger.add(sys.stderr, level="DEBUG")
    else:
        logger.add(sys.stderr, level="DEBUG")
        logger.add("logs/app.log", rotation="10 MB", level="DEBUG")


# Auto-configure on first import (backward compat)
_configure_logger()

log = logger
