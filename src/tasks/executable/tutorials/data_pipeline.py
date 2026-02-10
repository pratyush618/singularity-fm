from tasks import task
from common import logger
import time


@task(name="process_dataset", description="Simulates a complex data processing job with callbacks", notify=["log", "callback"], time_limit=60)
def process(dataset_id: str) -> dict:
  """
  Simulates heavy processing.
  """
  logger.info(f"Starting processing for dataset {dataset_id}...")

  # Simulate work
  time.sleep(2)

  # Calculate a score (simulated)
  score = 98.6

  logger.info(f"Finished processing {dataset_id}")

  return {"dataset_id": dataset_id, "score": score, "processed_at": time.time()}


@process.on_complete
def check_score(status, result, meta):
  """
  Callback that runs immediately after the task finishes.
  """
  if status == "success":
    score = result.get("score", 0)
    user_id = meta.get("user_id", "unknown")

    if score > 90:
      logger.info(f"🏆 HIGH SCORE {score} for user {user_id}! Triggering reward...")
      # In a real app, you might submit another task here:
      # acquire.tasks.submit("send_reward", user_id=user_id)
    else:
      logger.info(f"Dataset processed with score {score}")

  else:
    logger.error(f"Processing failed for dataset! Error: {result}")


# Usage:
# acquire.tasks.submit("process_dataset", dataset_id="ds_123", _meta={"user_id": "u_99"})
