# Background Task System

A developer-friendly, decorator-based interface for running background jobs in Singularity. Built on top of Celery, it provides a clean API for defining tasks, chaining callbacks, and configuring multi-channel notifications.

## Table of Contents
- [Quick Start](#quick-start)
- [Core Concepts](#core-concepts)
- [Project Structure](#project-structure)
- [Defining Tasks](#defining-tasks)
  - [The `@task` Decorator](#the-task-decorator)
  - [Arguments & Return Values](#arguments--return-values)
  - [Task Organization](#task-organization)
- [Notifications](#notifications)
  - [Channels Overview](#channels-overview)
  - [Per-Task Configuration](#per-task-configuration)
- [Callbacks & Chaining](#callbacks--chaining)
- [Tutorials](#tutorials)
  - [1. Simple Email Notification](#1-simple-email-notification)
  - [2. Data Processing Funnel](#2-data-processing-funnel)
  - [3. Resilient API Calls](#3-resilient-api-calls)
- [Submitting Tasks](#submitting-tasks)
- [Troubleshooting](#troubleshooting)

---

## Quick Start

1. **Create a task** in `src/tasks/executable/my_task.py`:

```python
from tasks import task
from common import logger

@task(name="hello_world", notify=["log"])
def hello(name: str):
    logger.info(f"Hello, {name}!")
    return f"Processed {name}"
```

2. **Submit it** from any service:

```python
# In your service method
self.tasks.submit("hello_world", name="Developer")
```

---

## Core Concepts

*   **`@task` Decorator**: Wraps your function to handle logging, error catching, and notifications automatically. It registers the task with Celery.
*   **`TaskRunner`**: The central service (available via `acquire.tasks`) that discovers tasks and handles submission.
*   **Notifications**: Automated alerts (Log, Webhook, WebSocket, etc.) sent when a task succeeds or fails.
*   **Callbacks**: Functions that run *after* a task completes, allowing you to chain logic.

---

## Project Structure

Tasks live in `src/tasks/executable/`. You can organize them however you like:

```
src/tasks/
├── executable/            # 🟢 YOUR TASKS GO HERE
│   ├── simple_task.py     # Single-file task
│   └── complex_job/       # Multi-file task directory
│       ├── __init__.py    # Contains @task decorator
│       ├── helpers.py     # Supporting logic
│       └── templates.py   # Task-specific assets
└── core/                  # 🔴 Framework Internals (Do not touch)
```

---

## Defining Tasks

### The `@task` Decorator

The decorator configures execution behavior and metadata.

```python
@task(
    name="unique_task_name",  # Required: Global specific indentifier
    description="Syncs user data", # Optional: For documentation/UI
    notify=["log", "webhook"],     # Optional: Channels to notify on completion
    max_retries=3,            # Optional: Automatic retry on exception
    retry_delay=60,           # Optional: Seconds between retries
    time_limit=300,           # Optional: Hard timeout in seconds
)
def my_function(...): ...
```

### Arguments & Return Values
*   **Arguments**: Must be JSON-serializable (int, str, dict, list). Avoid passing complex objects like DB models; pass IDs instead.
*   **Return Values**: Must also be JSON-serializable if you want them sent in notifications or Webhooks.

### Task Organization
For complex tasks, use a directory:
1.  Create `src/tasks/executable/my_job/`
2.  Add `__init__.py`
3.  Define the task in `__init__.py` or import it there.
4.  The `TaskRunner` will automatically find it.

---

## Notifications

You can notify multiple channels when a task finishes.

### Channels Overview

| Channel | Key | Behavior | Configuration |
|:---|:---|:---|:---|
| **Log** | `"log"` | Logs to console/file via Loguru. | None required. |
| **Callback** | `"callback"` | Runs a Python function. | Use `@task.on_complete`. |
| **Webhook** | `"webhook"` | POSTs JSON to a URL. | Via `notify_config`. |
| **WebSocket** | `"websocket"` | Publishes to Redis for frontend. | via `config.settings`. |

### Per-Task Configuration

Configure individual channels using `notify_config`.

```python
from tasks import task, WebhookConfig

# Webhook Configuration
hook_config = WebhookConfig(
    url="https://hooks.slack.com/services/...",
    headers={"Content-Type": "application/json"},
    method="POST"
)

@task(
    name="notify_slack",
    notify=["webhook"],
    notify_config={"webhook": hook_config} # keys match channel names
)
def slack_notifier(msg: str):
    return {"text": msg}
```

---

## Callbacks & Chaining

Callbacks run **synchronously** in the worker process immediately after the task finishes.

```python
@task(name="import_file", notify=["callback"])
def import_file(path: str):
    # ... processing ...
    return {"count": 100}

@import_file.on_complete
def on_import_done(status, result, meta):
    """
    status: "success" | "failure"
    result: return value or error message
    meta: context dict passed at submit time
    """
    if status == "success":
        print(f"Imported {result['count']} records for user {meta.get('user_id')}")
    else:
        print(f"Import failed: {result}")
```

---

## Tutorials

### 1. Simple Email Notification
*Goal: Send an email via a webhook.*

```python
# src/tasks/executable/email_tasks.py
from tasks import task, WebhookConfig

email_webhook = WebhookConfig(
    url="https://api.email-provider.com/v3/send",
    headers={"Authorization": "Bearer API_KEY"}
)

@task(name="send_welcome_email", notify=["webhook"], notify_config={"webhook": email_webhook})
def send_welcome(email: str, name: str):
    # The return value is sent as the webhook payload
    return {
        "to": email,
        "subject": "Welcome!",
        "body": f"Hi {name}, welcome to Singularity!"
    }
```

### 2. Data Processing Funnel
*Goal: Process data and verify it using callbacks.*

```python
# src/tasks/executable/data_pipeline.py
from tasks import task
from common import logger

@task(name="process_dataset", notify=["log", "callback"])
def process(dataset_id: str):
    logger.info(f"Crunching numbers for {dataset_id}...")
    # ... complex math ...
    return {"dataset_id": dataset_id, "score": 98.6}

@process.on_complete
def check_score(status, result, meta):
    if status == "success" and result["score"] > 90:
        logger.info(f"HIGH SCORE DETECTED: {result['score']}")
        # Could even submit another task here!
        # acquire.tasks.submit("generate_certificate", id=result["dataset_id"])
```

### 3. Resilient API Calls
*Goal: Fetch data from a flaky external API with retries.*

```python
# src/tasks/executable/sync_tasks.py
import requests
from tasks import task

@task(
    name="sync_external_data",
    max_retries=3,      # Retry up to 3 times
    retry_delay=10,     # Wait 10s between retries
    notify=["log"]
)
def sync_data(source_id: str):
    resp = requests.get(f"https://api.flakey.com/data/{source_id}", timeout=5)
    resp.raise_for_status() # Raises exception -> triggers retry
    return resp.json()
```

---

## Submitting Tasks

Inject `acquire.tasks` into your service.

```python
class MyService:
    def __init__(self, acquire):
        self.tasks = acquire.tasks

    async def trigger_job(self):
        # 1. Basic Submission
        self.tasks.submit("hello_world", name="Alice")

        # 2. With Metadata (Passed to notifications/callbacks)
        self.tasks.submit(
            "process_data",
            item_id="123",
            _meta={"user_id": "u_999", "request_id": "req_abc"}
        )

        # 3. With Delay (Countdown)
        self.tasks.submit("remind_user", _countdown=3600) # Run in 1 hour
```

---

## Troubleshooting

*   **`ValueError: Task 'xyz' not found`**: Use `runner.list_tasks()` to see registered tasks. Ensure your file is in `src/tasks/executable/` and ends with `.py`.
*   **Import Errors**: If you moved files, ensure imports are correct. Use `from tasks import task`.
*   **Serialization Error**: Ensure function arguments and return values are JSON-serializable (no generic Objects).
*   **Notifications Not Sending**: Check `notify=["webhook"]` is set and `notify_config` or `_meta` provides the necessary URL/config.
