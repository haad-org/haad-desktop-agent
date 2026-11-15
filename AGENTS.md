# desktop-agent Architecture

This document outlines the architecture, layout, and operation of **desktop-agent**, a lightweight, code-first daemon for bridging desktop PCs/laptops into Home Assistant via MQTT Auto-Discovery.

---

## 📂 Project Structure & Ecosystem

- **`desktop-agent`**: The core framework for the client device (`/home/markus/programming/PycharmProjects/desktop-agent`).
- **`haad-mqtt-autodiscovery`**: A standalone, versionable library utilized by both `desktop-agent` and `haad` to map Python classes to Home Assistant's native MQTT Discovery format.

## 🏗️ Architecture Overview

The `desktop-agent` framework emphasizes a "Config as Code" paradigm, where the configuration is a pure Python script leveraging a contextual DSL. There is no runtime YAML configuration required for entities.

```mermaid
graph TD
    Config[config_silver.py] -- with DesktopAgent() as agent --> ContextVar[_ACTIVE_AGENT]
    Config -- instantiates --> ShellButton[Shell Components]
    ShellButton -- detects context & registers via --> ComponentMixin
    ContextVar -- connects to --> MQTT[AIOMQTT Broker]
    ComponentMixin -- spawns polling loops --> PollingMixin
    PollingMixin -- executes --> Subprocess[Shell Commands]
```

### 1. The Context Manager & DSL

- **Context Magic**: `desktop-agent` utilizes Python's `contextvars` to track the active agent instantiation. Wrapping the initialization of components inside a `with DesktopAgent(...) as agent:` block allows components like `ShellSwitch` or `ShellButton` to automatically attach themselves to the daemon without boilerplate `.add()` loops.
- **Component Mixins**: Custom hardware components utilize `ComponentMixin` for registration and `PollingMixin` to automatically attach `asyncio` loops tied to the agent's core runtime.

### 2. Environment Configurations

- **`.env` files**: Configuration for the MQTT Broker (IP, port, username, password) should be decoupled from the Python code itself to allow standalone deployments. The framework leverages `python-dotenv` to inject `MQTT_BROKER`, `MQTT_USER`, `MQTT_PW`, and `MQTT_PORT` into the runtime.

### 3. Components & Shell Execution

The system provides several core `Shell*` components bridging `haad-mqtt-autodiscovery` with the host OS:
- `ShellButton`: Write-only fire-and-forget shell executions.
- `ShellSwitch`: State-tracking dual execution (`command_on`, `command_off`, `command_state`).
- `ShellSensor`: Read-only text or numeric polling sensors.
- `ShellNumber`: Read-write value tracking.

All commands run asynchronously via `asyncio.create_subprocess_exec` (`desktop_agent/commands.py`): no shell, a timeout (10s, then the process is killed), and `{value}` is always one argument. Pipes and other shell syntax are rejected at config load.

State entities (`ShellStateMixin`) either poll `command_state` or, with `watch=True`, keep `<command> --watch` running and apply every output line. A stream that ends is restarted with a backoff (1s..30s) and polled once in between. Prefer `sysctrl` (C client, about 1 ms) over `system-control` in commands.

`InputActivitySensor` (`desktop_agent/components/input.py`) is a binary sensor that is ON while the keyboard or a mouse is used, until there was no input for `idle_timeout` seconds. It reads the event devices of `/proc/bus/input/devices` with a `mouse` or `leds` handler (so not power buttons or headphone media keys) directly, so the user must be in the `input` group, and only publishes the changes between active and idle.

Tests: `.venv/bin/python -m pytest`.

### Documentation

`docs/` holds the user documentation: `configuration.md` and `architecture.md`. Update the matching page with every
change of behavior or configuration.

### 4. Observability

- **Prometheus Exporter**: The `DesktopAgent` runs an embedded Prometheus exporter (via `prometheus-client`, default port `:8000`). It tracks:
  - `desktop_mqtt_rx_total` (Incoming command count)
  - `desktop_mqtt_tx_total` (Outgoing state updates / discovery payloads)
  - `desktop_mqtt_connection_status` (Gauge for broker health)
  - `desktop_command_executions_total` (Labeled by component type and execution status)

### 🛠️ Common Operations

- **Run the daemon**: `desktop-agent run -c config_silver.py` (Leveraging `click` CLI)
- **Dependencies**: Uses `uv` for ultra-fast deterministic builds (`uv sync`).
