"""{{project_name}} — powered by Singularity."""

from singularity import Singularity
from settings import Settings

app = Singularity(settings=Settings())
