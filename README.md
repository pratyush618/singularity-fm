# Singularity — Modular Python Backend Template

A production-ready, modular backend template built with **FastAPI**, **Celery**, **SQLAlchemy**, and **Redis**. Designed for scalability, maintainability, and developer experience.

![Status](https://img.shields.io/badge/status-active-success.svg)
![Python](https://img.shields.io/badge/python-3.12+-blue.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

## 📌 Features

*   **Modular Service Architecture**: Logic separated into self-contained modules (`src/services/`).
*   **CLI Tooling**: Manage services, scripts, and tasks from the command line (`services`, `scripts`, `tasks`).
*   **Service Generator**: Scaffold new services with composable templates and mixins (`services create`).
*   **Inter-service RPC**: Auto-discoverable RPC with blacklist enforcement, Redis-backed heartbeat, and remote HTTP calls.
*   **Webhook Support**: Base webhook class with signature verification, event routing, and handler dispatch.
*   **Background Tasks**: Robust, decorator-based task system with pluggable notifications (`@task`).
*   **Dependency Injection**: Clean `Acquire` container for accessing services and components.
*   **Real-time Updates**: Integrated WebSocket manager with Redis Pub/Sub support.
*   **Database**: Async SQLAlchemy with migration support (Alembic).
*   **Type Safety**: Fully typed codebase enforced by `mypy`.
*   **Tooling**: Pre-configured `uv`, `ruff`, and `pre-commit` hooks.

---

## 🏗️ Architecture

The project follows a modular monolith structure.

```mermaid
---
config:
  layout: dagre
  theme: dark
  themeVariables:
    primaryColor: "#1f1f1f"
    edgeLabelBackground: "#1f1f1f"
    mainBkg: "#121212"
    clusterBkg: "#1a1a1a"
    clusterBorder: "#333333"
    lineColor: "#e0e0e0"
---
graph TD
    %% --- TOP LAYER: EXTERNAL ACCESS ---
    subgraph ClientLayer ["External Access"]
        Client([Client / Browser])
        WebhookSrc([Webhook Provider])
    end

    %% --- SIDE LAYER: CLI ---
    CLI["CLI Tools"]

    %% --- MIDDLE LAYER: APP CORE ---
    subgraph AppCore ["Application Core"]
        direction TB
        API["FastAPI App"]
        Manager["Service Manager"]

        subgraph Services ["Domain Services"]
            direction LR
            ServiceA["User Service"]
            MoreServices["..."]
            ServiceB["Payment Service"]
            WebhookSvc["Webhook Service"]
        end

        RPC["RPC Registry"]
        Tasks["Task Runner"]
    end

    %% --- RIGHT LAYER: REMOTE ---
    Remote([Remote Microservice])

    %% --- BOTTOM LAYER: INFRASTRUCTURE ---
    subgraph Infra ["Infrastructure"]
        direction TB
        DB[("PostgreSQL")]
        Redis[("Redis")]
        Worker["Celery Worker"]
    end

    %% --- CONNECTIONS ---

    %% 1. Ingress
    Client -->|HTTP / WebSocket| API
    WebhookSrc -->|POST Event| API
    API -->|Route| Manager

    %% 2. CLI Management
    CLI -.->|Manage| Manager

    %% 3. Dependency Injection
    Manager -->|Inject| ServiceA
    Manager -.->|Any # of Services| MoreServices
    Manager -->|Inject| ServiceB
    Manager -->|Inject| WebhookSvc
    Manager -->|Inject| Tasks

    %% 4. Inter-service RPC
    ServiceA <-->|RPC Call| RPC
    ServiceB <-->|RPC Call| RPC
    RPC -->|Heartbeat / Publish| Redis
    RPC <-.->|HTTP Discovery| Remote

    %% 5. Data Persistence
    ServiceA -->|SQL Query| DB
    ServiceB -->|SQL Query| DB

    %% 6. Async Worker Flow
    Tasks -->|Push Job| Redis
    Redis -->|Consume| Worker
    Worker -.->|Async Result| Redis
    Redis -.->|Pub/Sub Notify| API

    %% --- STYLING (Dark Mode Optimized) ---
    %% Deep backgrounds with bright/neon borders for high contrast

    classDef client fill:#0d47a1,stroke:#64b5f6,color:#ffffff,stroke-width:2px;
    classDef app fill:#1b5e20,stroke:#69f0ae,color:#ffffff,stroke-width:2px;
    classDef infra fill:#4a148c,stroke:#e040fb,color:#ffffff,stroke-width:2px;
    classDef worker fill:#e65100,stroke:#ffb74d,color:#ffffff,stroke-width:2px;
    classDef rpc fill:#006064,stroke:#4dd0e1,color:#ffffff,stroke-width:2px;
    classDef cli fill:#37474f,stroke:#90a4ae,color:#ffffff,stroke-width:2px;
    classDef placeholder fill:none,stroke:#b0bec5,stroke-width:2px,stroke-dasharray: 5 5,color:#b0bec5;

    class Client,WebhookSrc client;
    class API,Manager,ServiceA,ServiceB,WebhookSvc,Tasks app;
    class DB,Redis infra;
    class Worker worker;
    class RPC,Remote rpc;
    class CLI cli;
    class MoreServices placeholder;

    %% Light grey connection lines to stand out against the dark background
    linkStyle default stroke:#cfd8dc,stroke-width:2px,fill:none;
```

### Directory Structure

```
src/
├── app.py                 # Application entry point
├── cli/                   # 🔧 CLI Entry Points
│   ├── scripts.py         # Script management CLI
│   ├── services.py        # Service management CLI
│   └── tasks.py           # Task management CLI
├── config/                # Environment configuration
├── common/                # Shared utilities (logger, websocket, etc.)
├── database/              # DB connection & models
├── microservices/         # 🔗 Microservice Layer
│   └── __base/
│       ├── microservice.py
│       └── rpc/           # RPC module (registry, proxy, client)
├── services/              # 🔷 Business Logic Modules
│   ├── __base/            # DI Container (Acquire, Manager)
│   │   ├── discovery.py   # Service discovery & introspection
│   │   ├── generator.py   # Composable service scaffolding
│   │   └── webhook.py     # Base webhook class
│   ├── auth/              # Example Service
│   └── users/             # Example Service
├── tasks/                 # 🔶 Background Task System
│   ├── core/              # Framework internals
│   └── executable/        # Your Task Definitions
└── scripts/               # Management scripts
```

---

## 🚀 Getting Started

### Prerequisites
*   Python 3.12+
*   Redis (running locally or via Docker)
*   PostgreSQL (optional for simple demos)
*   `uv` (package manager)

### Installation

1.  **Clone & Install Dependencies**
    ```bash
    git clone https://github.com/pratyush618/singularity-fm.git
    cd singularity-fm
    uv sync
    ```

2.  **Environment Setup**
    Copy `.env.example` to `.env` and configure your Redis/DB URLs.
    ```bash
    cp .env.example .env
    ```

3.  **Run Development Server**
    ```bash
    uv run python src/app.py --dev
    ```
    *   API: `http://localhost:8000`
    *   Docs: `http://localhost:8000/docs`

    Additional flags:
    ```bash
    uv run python src/app.py --dev --no-heartbeat  # Disable RPC heartbeat loop
    ```

---

## 🛠️ Developing Services

Services isolate business logic. They are automatically discovered and injected.

### Using the CLI

The `services` CLI provides commands to manage your services:

```bash
services list                 # List all discovered services
services list --detailed      # Show methods, routes, and metadata
services list --all           # Include core/internal services
services info <name>          # Detailed info for a specific service
services create <name>        # Scaffold a new service (interactive)
services delete <name>        # Soft-disable or hard-delete a service
services enable <name>        # Re-enable a soft-disabled service
services validate <name>      # Validate service structure
services graph                # Visualize service dependency graph
services graph --dot          # Output in Graphviz DOT format
```

### Creating a Service

The fastest way is using the generator with composable templates:

```bash
# CRUD service with RPC and database mixins
services create v1/payments --template crud --rpc --db

# Minimal read-only service
services create v1/health --template minimal

# Webhook receiver
services create v1/stripe --template webhook
```

**Base templates**: `crud`, `minimal`, `empty`, `webhook`
**Mixins**: `--rpc`, `--websocket`, `--auth`, `--db`

Or create manually — add `src/services/my_service/service.py`:

```python
from services.__base import Service

class MyService(Service):
    def __init__(self, acquire):
        super().__init__(acquire)
        self.db = acquire.async_session
        self.tasks = acquire.tasks

    async def get(self):
        return {"status": "ok"}
```

Services are auto-discovered by the Manager — no manual registration needed.

### Disabling / Deleting

```bash
services delete my_service --soft   # Disable discovery (preserves files)
services delete my_service --hard   # Remove files permanently
services enable my_service          # Re-enable a soft-disabled service
```

---

## 🔗 Inter-service RPC

Services can call each other via the RPC system. Expose a service by setting `rpc_exposed = True` and optionally define a `blacklist` to restrict callers.

```python
class PaymentsService(Service):
    rpc_exposed = True
    blacklist = ["public"]  # Block specific callers

    async def charge(self, user_id: str, amount: float):
        return {"charged": amount}
```

Call from another service:

```python
from microservices.__base.rpc import rpc

result = await rpc("orders").payments.charge(user_id="abc", amount=9.99)
```

The RPC registry supports both local (in-process) and remote (HTTP) service discovery. Remote services are discovered via Redis with a heartbeat loop (30s interval, 60s TTL) that can be disabled with `--no-heartbeat`.

---

## 🪝 Webhooks

Create webhook receiver services using the `BaseWebhook` base class:

```python
from services.__base.webhook import BaseWebhook

class StripeWebhookService(BaseWebhook):
    events = {
        "invoice.paid": "handle_invoice_paid",
        "customer.created": "handle_customer_created",
    }

    def verify(self, headers: dict, raw_body: bytes) -> bool:
        # Verify webhook signature
        return True

    def get_event_type(self, headers: dict, payload: dict) -> str:
        return payload.get("type", "unknown")

    async def handle_invoice_paid(self, payload: dict, headers: dict):
        return {"status": "processed"}
```

Or scaffold one with the CLI:

```bash
services create v1/stripe --template webhook
```

---

## ⚡ Background Tasks

The project includes a powerful task engine. See [src/tasks/README.md](src/tasks/README.md) for full documentation.

### Quick Example

```python
# src/tasks/executable/email.py
from tasks import task

@task(name="send_email", notify=["log", "webhook"])
def send_email(to: str):
    print(f"Sending to {to}")
```

### Submitting
```python
# From any service
self.acquire.tasks.submit("send_email", to="user@example.com")
```

---

## 💡 Troubleshooting

### Common Issues

**1. `ImportError: cannot import name ...`**
*   **Cause**: Circular imports or bad path.
*   **Fix**: Use relative imports inside packages. Ensure `__all__` is correct in `__init__.py` files.

**2. `ModuleNotFoundError: No module named 'tasks' (or similar)`**
*   **Cause**: Running python from wrong directory.
*   **Fix**: Always run from project root: `uv run python src/app.py`.

**3. Celery Worker Not Picking Tasks**
*   **Cause**: Redis not running or mismatched Broker URL.
*   **Fix**: Check `.env` matches your Redis instance. Check logs for connection errors.

**4. `Address already in use`**
*   **Cause**: Server didn't shut down cleanly.
*   **Fix**: Kill the process on port 8000 (or change port in `src/app.py`).

### Debugging
*   **Logs**: Check the console output. We use `loguru` for structured, colorful logs.
*   **Interactive Shell**:
    ```bash
    uv run python
    >>> from services.__base.context import get_context
    >>> ctx = get_context()
    ```

---

## 🤝 Contributing

1.  **Format Code**: `ruff check . --fix`
2.  **Type Check**: `mypy .`
3.  **Pre-commit**: ensure hooks are installed (`pre-commit install`).

---

