# Singularity — Modular Python Backend Template

A production-ready, modular backend template built with **FastAPI**, **Celery**, **SQLAlchemy**, and **Redis**. Designed for scalability, maintainability, and developer experience.

![Status](https://img.shields.io/badge/status-active-success.svg)
![Python](https://img.shields.io/badge/python-3.12+-blue.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

## 📌 Features

*   **Modular Service Architecture**: Logic separated into self-contained modules (`src/services/`).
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
    %% --- TOP LAYER: CLIENT ---
    subgraph ClientLayer ["External Access"]
        Client([Client / Browser])
    end

    %% --- MIDDLE LAYER: APP CORE ---
    subgraph AppCore ["Application Core"]
        direction TB
        API["FastAPI App"]
        Manager["Service Manager"]
        
        %% Added 'direction LR' to make services sit side-by-side
        subgraph Services ["Domain Services"]
            direction LR
            ServiceA["User Service"]
            MoreServices["..."]
            ServiceB["Payment Service"]
        end
        
        Tasks["Task Runner"]
    end

    %% --- BOTTOM LAYER: INFRASTRUCTURE ---
    subgraph Infra ["Infrastructure Data"]
        direction TB
        DB[("PostgreSQL")]
        Redis[("Redis Cache")]
        Worker["Celery Worker"]
    end

    %% --- CONNECTIONS ---
    %% EDGES REMAIN UNCHANGED AS REQUESTED
    
    %% 1. Ingress
    Client -->|HTTP / WebSocket| API
    API -->|Request Object| Manager
    
    %% 2. Dependency Injection Flow
    Manager -->|Inject| ServiceA
    Manager -.->|Any # of Services| MoreServices
    Manager -->|Inject| ServiceB
    Manager -->|Inject| Tasks
    
    %% 3. Data Persistence
    ServiceA -->|SQL Query| DB
    ServiceB -->|SQL Query| DB
    
    %% 4. Async Worker Flow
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
    
    %% Style for the "..." placeholder (Light dashed line for visibility)
    classDef placeholder fill:none,stroke:#b0bec5,stroke-width:2px,stroke-dasharray: 5 5,color:#b0bec5;

    class Client client;
    class API,Manager,ServiceA,ServiceB,Tasks app;
    class DB,Redis infra;
    class Worker worker;
    class MoreServices placeholder;

    %% Light grey connection lines to stand out against the dark background
    linkStyle default stroke:#cfd8dc,stroke-width:2px,fill:none;
```

### Directory Structure

```
src/
├── app.py                 # Application entry point
├── config/                # Environment configuration
├── common/                # Shared utilities (logger, websocket, etc.)
├── database/              # DB connection & models
├── services/              # 🔷 Business Logic Modules
│   ├── __base/            # DI Container (Acquire, Manager)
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

---

## 🛠️ Developing Services

Services isolate business logic. They are automatically discovered and injected.

### 1. Create a Service
Create `src/services/my_service/service.py`:

```python
from services.__base import Service

class MyService(Service):
    def __init__(self, acquire):
        super().__init__(acquire)
        # Access other components via acquire
        self.db = acquire.async_session
        self.tasks = acquire.tasks

    async def do_something(self, name: str):
        return f"Hello {name}"
```

### 2. Register via `__init__.py`
In `src/services/my_service/__init__.py`:

```python
from .service import MyService
__all__ = ["MyService"]
```

### 3. Use in API
Your service is now available in `acquire`:

```python
@app.get("/hello")
async def hello(manager: Manager = Depends(get_manager)):
    # Auto-injected
    return await manager.acquire.my_service.do_something("World")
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

**Built with ❤️ by the Singularity Team**
