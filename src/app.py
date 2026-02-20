"""
This module contains the main application setup.
"""

import argparse
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from common.logger import log as logger
from microservices.__base.rpc import get_registry
from services.__base.manager import Manager


@asynccontextmanager
async def lifespan(app: FastAPI):
  # Startup
  await manager.startup()
  yield
  # Shutdown
  await manager.shutdown()


app = FastAPI(lifespan=lifespan)
app.add_middleware(
  CORSMiddleware,
  allow_origins=["*"],  # Allow specific origins
  allow_credentials=True,
  allow_methods=["*"],  # Allow all methods (GET, POST, etc.)
  allow_headers=["*"],  # Allow all headers
)


manager = Manager(app)
manager.register_middlewares()
manager.register_services()


@app.get("/_rpc/spec", include_in_schema=False)
def rpc_spec():
  """Expose RPC spec for remote service discovery."""
  return get_registry().generate_spec()


def main():
  import os

  parser = argparse.ArgumentParser(description="Run the FastAPI application.")
  parser.add_argument("--dev", action="store_true", help="Run in development mode with Uvicorn.")
  parser.add_argument("--host", type=str, default="0.0.0.0", help="Host to run the server on.")
  parser.add_argument("--port", type=int, default=8000, help="Port to run the server on.")
  parser.add_argument("--workers", type=int, default=4, help="Number of workers to run the server on.")
  parser.add_argument("--timeout", type=int, default=600, help="Worker timeout in seconds.")
  parser.add_argument("--no-heartbeat", action="store_true", help="Disable the RPC heartbeat loop.")
  args = parser.parse_args()

  if args.no_heartbeat:
    os.environ["SINGULARITY_NO_HEARTBEAT"] = "1"

  if args.dev:
    import uvicorn

    uvicorn.run("app:app", host=args.host, port=args.port, reload=True, reload_excludes=["src/scripts/*", "src/servers/*", "src/tests/*", "*junk/*"])
  else:
    import subprocess

    try:
      subprocess.run([
        "gunicorn",
        "src.app:app",
        "--log-level",
        "info",
        "--workers",
        f"{args.workers}",
        "--worker-class",
        "uvicorn.workers.UvicornWorker",
        "--bind",
        f"{args.host}:{args.port}",
        "--timeout",
        f"{args.timeout}",
        "--keep-alive",
        "10",
        "--graceful-timeout",
        "60",
        "--pythonpath",
        "src",
      ])
    except KeyboardInterrupt:
      logger.info("\nServer has been shut down gracefully.")
    except Exception as e:
      logger.info(f"An error occurred: {e}")


if __name__ == "__main__":
  main()
