# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] — 2026-08-07

Initial public release. Library extraction from the original monorepo into a
reusable `singularity` package distributed as `singularity-fm` on PyPI.

### Added
- Convention-based service auto-discovery via `Manager` (scans top-level
  `services/` for `service.py` files; module path becomes the API prefix).
- Dependency-injection container `Acquire` exposing `settings`, `logger`,
  `cache`, `event_bus`, `ws_manager`, and optionally `db_session` and `tasks`
  when the corresponding extras are installed.
- Event bus over Redis pub/sub for inter-service notifications.
- Hook system (`HookContext`) for lifecycle interception, plus method-level
  caching, exception filters, and auto-emitted service events.
- Action visibility (`public` / `protected` / `private`) to control whether an
  endpoint is reachable over HTTP, over RPC, or neither.
- Background task layer on Celery with `@task` decorator, `.on_complete`
  callbacks, and pluggable notification channels (callback, log, webhook,
  websocket).
- Webhook scaffolding (`BaseWebhook`).
- Testing harness with mocks for `Acquire`, RPC, and microservices, and a
  `ServiceTestClient` for isolated service tests.
- CLI: `singularity new`, `dev`, `generate`, `services`, `tasks`, `scripts`.
- Optional extras: `[sql]` (alembic, asyncpg, sqlalchemy), `[mongo]`
  (pymongo async + beanie), `[tasks]` (celery, redis), `[auth]` (pyjwt),
  `[dashboard]` (textual), and `[all]`.
- PEP 561 typed marker (`py.typed`) so consumers get inline type checking.

#### Inter-service RPC
- Uniform call syntax for local and remote targets — `rpc("caller").target.method()`
  or a class-level `rpc.remote("target")` descriptor.
- Local calls dispatch in-process through the target's hook chain, so behavior
  is unchanged when a service later moves to its own deployment.
- Remote peers are discovered through Redis, refreshed on a heartbeat that also
  evicts deployments whose registration has expired.
- Arguments are split between query string and JSON body the way FastAPI reads
  them, so a call that works locally lands identically on a remote service.
- Pooled HTTP connections, and every failure surfaces as an `RPCError` subclass
  with a diagnostic hint — `httpx` exceptions never reach the caller.
- `RPCGuardMiddleware` enforces the callee's blacklist server-side, with opt-in
  API-key authentication (`rpc_require_api_key`) for locking down a mesh.
- Typed stub generation for editor autocomplete (`singularity services stubs`).

#### Cross-repo microservices
- `Microservice` descriptor for calling services in a separate codebase, with
  per-repo URL, API key, timeout, and API prefix.
- Convention-based URL construction (`post_order_payment` →
  `POST {host_url}{prefix}/{service}/order_payment`), single- and
  multi-service modes, and the same transport as remote RPC.
- `singularity services graph` renders both in-codebase RPC edges and
  cross-repo dependencies.

[0.1.0]: https://github.com/pratyush618/singularity-fm/releases/tag/0.1.0
