# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] — 2026-05-18

Initial public release. Library extraction from the original monorepo into a
reusable `singularity` package distributed as `singularity-fm` on PyPI.

### Added
- Convention-based service auto-discovery via `Manager` (scans top-level
  `services/` for `service.py` files; module path becomes the API prefix).
- Dependency-injection container `Acquire` exposing `settings`, `logger`,
  `cache`, `event_bus`, `ws_manager`, and optionally `db_session` and `tasks`
  when the corresponding extras are installed.
- Event bus over Redis pub/sub for inter-service notifications.
- Inter-service RPC with typed stub generation (`singularity stubs`) and
  registry-based discovery.
- Background task layer on Celery with `@task` decorator,
  `.on_complete` callbacks, and pluggable notification channels
  (callback, log, webhook, websocket).
- Hook system (`HookContext`) for lifecycle interception.
- Webhook scaffolding (`BaseWebhook`).
- Testing harness with mocks for `Acquire`, RPC, microservices, and a
  `ServiceTestClient` for isolated service tests.
- CLI: `singularity new`, `services`, `tasks`, `scripts`, `stubs`.
- Optional extras: `[sql]` (alembic, asyncpg, sqlalchemy), `[mongo]`
  (pymongo async + beanie), `[tasks]` (celery, redis), `[auth]` (pyjwt),
  `[dashboard]` (textual), and `[all]`.
- PEP 561 typed marker (`py.typed`) so consumers get inline type checking.

[0.1.0]: https://github.com/pratyush618/singularity-fm/releases/tag/v0.1.0
