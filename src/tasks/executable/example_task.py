"""
Example task demonstrating the @task decorator and .on_complete callback.

This serves as a reference implementation for developers creating new tasks.
Delete or modify this file as needed — it's here to show the patterns.
"""

from common import logger
from tasks import task


@task(
  name="example_task",
  description="A demo task that showcases the task decorator and callback system",
  notify=["log", "callback"],
  max_retries=2,
  retry_delay=30,
)
def example_task(message: str, count: int = 1) -> dict:
  """Process a message the specified number of times.

  Args:
    message: The message to process.
    count: Number of times to process (default: 1).

  Returns:
    A dict with the processing results.
  """
  logger.info(f"Processing message: '{message}' x{count}")

  # Simulate some work
  results = []
  for i in range(count):
    results.append(f"Processed #{i + 1}: {message.upper()}")

  return {
    "processed_count": count,
    "results": results,
  }


@example_task.on_complete
def on_example_complete(status: str, result: dict, meta: dict):
  """Called automatically when example_task finishes.

  Args:
    status: "success" or "failure"
    result: The return value of the task (or None on failure)
    meta: Contextual metadata passed at submit time
  """
  if status == "success":
    logger.info(
      "Example task callback fired",
      processed_count=result.get("processed_count"),
      user_id=meta.get("user_id"),
    )
  else:
    logger.warning("Example task failed", meta=meta)
