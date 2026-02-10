from tasks import task, WebhookConfig

# Configuration for the email provider
email_webhook = WebhookConfig(url="https://api.email-provider.com/v3/send", headers={"Authorization": "Bearer DEMO_KEY"}, method="POST")


@task(name="send_welcome_email", description="Sends a welcome email via webhook", notify=["webhook", "log"], notify_config={"webhook": email_webhook})
def send_welcome(email: str, name: str) -> dict:
  """
  Sends a welcome email.

  The return value of this function becomes the payload sent to the webhook.
  """
  return {"to": email, "subject": "Welcome to Singularity!", "body": f"Hi {name}, we're glad to have you on board.", "template_id": "welcome_v1"}


# Usage:
# acquire.tasks.submit("send_welcome_email", email="user@example.com", name="Alice")
