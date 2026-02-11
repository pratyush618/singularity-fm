from services.__base.rpc import get_registry
import asyncio
from tasks.core.base_task import task


@task(name="rpc.heartbeat", max_retries=3, retry_delay=5)
def heartbeat():
  """Refresh RPC registry keys in Redis to keep service discovery alive."""
  # Run the async publish method synchronously
  try:
    asyncio.run(get_registry().publish_to_redis(ttl=60))
    return "Heartbeat sent: TTL refreshed"
  except Exception as e:
    # In case of event loop issues
    return f"Heartbeat failed: {e}"
