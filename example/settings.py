"""Project settings — extend SingularitySettings with your own fields."""

from singularity import SingularitySettings


class Settings(SingularitySettings):
    # Add project-specific settings here
    # stripe_api_key: str = ""

    # Connection details for a service living in a separate repo.
    # See services/todos/service.py for how these are used.
    billing_host_url: str = "http://localhost:8001"
    billing_api_key: str = ""
