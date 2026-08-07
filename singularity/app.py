"""Singularity application class — the main entry point for users."""

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from singularity.config import Settings, configure, get_settings
from singularity.core.manager import Manager
from singularity.rpc import get_registry


class Singularity:
    """Convention-based FastAPI microservices framework.

    Usage::

        from singularity import Singularity
        from settings import Settings

        app = Singularity(settings=Settings())

    Then run with: ``singularity dev`` or ``uvicorn app:app.fastapi --reload``
    """

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        prefix: str = "/api",
        services_dir: str | Path = "services",
        middlewares_dir: str | Path = "middlewares",
        tasks_dir: str | Path = "tasks/executable",
        project_root: str | Path | None = None,
        cors: bool = True,
        acquire: Any = None,
    ):
        # Resolve project root
        self.project_root = Path(project_root) if project_root else Path.cwd()

        # Ensure project root is on sys.path so user's services/ etc. are importable
        root_str = str(self.project_root)
        if root_str not in sys.path:
            sys.path.insert(0, root_str)

        # Configure settings
        if settings:
            configure(settings)
        self.settings = get_settings()

        # Resolve directories relative to project root
        self.services_dir = str(self.project_root / services_dir)
        self.middlewares_dir = str(self.project_root / middlewares_dir)
        self.tasks_dir = str(self.project_root / tasks_dir)

        # Create FastAPI app with lifespan
        self.fastapi = FastAPI(lifespan=self._lifespan)

        if cors:
            self.fastapi.add_middleware(
                CORSMiddleware,
                allow_origins=["*"],
                allow_credentials=True,
                allow_methods=["*"],
                allow_headers=["*"],
            )

        # Create Manager and register
        self.manager = Manager(
            self.fastapi,
            prefix=prefix,
            services_dir=self.services_dir,
            middlewares_dir=self.middlewares_dir,
            acquire=acquire,
        )

        # Register middlewares (silently skip if dir doesn't exist)
        if os.path.isdir(self.middlewares_dir):
            self.manager.register_middlewares()

        # Register services
        self.manager.register_services()

        # RPC spec endpoint
        @self.fastapi.get("/_rpc/spec", include_in_schema=False)
        def rpc_spec():
            return get_registry().generate_spec()

    @asynccontextmanager
    async def _lifespan(self, app: FastAPI):
        await self.manager.startup()
        yield
        await self.manager.shutdown()

    def run(self, *, host: str = "0.0.0.0", port: int = 8000, reload: bool = False, workers: int = 4):
        """Run the application server."""
        if reload:
            import uvicorn

            uvicorn.run(
                "app:app.fastapi",
                host=host,
                port=port,
                reload=True,
                reload_excludes=["scripts/*", "tests/*"],
            )
        else:
            import subprocess

            subprocess.run([
                "gunicorn",
                "app:app.fastapi",
                "--worker-class",
                "uvicorn.workers.UvicornWorker",
                "--bind",
                f"{host}:{port}",
                "--workers",
                str(workers),
                "--timeout",
                "600",
                "--keep-alive",
                "10",
            ])
