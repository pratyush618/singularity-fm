"""Send welcome email to new users.

Demonstrates:
  - @task decorator with notification channels
  - .on_complete callback
"""

from singularity.common.logger import logger
from singularity.tasks import task


@task(name="send_welcome", notify=["log"], description="Send welcome email to a new user")
def send_welcome(user_id: str, email: str) -> dict:
    """Send a welcome email (simulated)."""
    logger.info("Sending welcome email", user_id=user_id, email=email)
    # In a real app: call email API here
    return {"sent_to": email, "user_id": user_id}


@send_welcome.on_complete
def on_welcome_sent(status: str, result, meta: dict):
    if status == "success":
        logger.info("Welcome email sent", result=result)
    else:
        logger.error("Welcome email failed")
