<h1 align="center">desktop-agent</h1>
<p align="center">
(<strong class="html-attribute">D</strong>esktop <strong class="html-attribute">A</strong>gent for Home Assistant Auto-Discovery)
</p>

`desktop-agent` is an asynchronous, code-first daemon built to bridge your desktop PC or laptop securely and reliably into Home Assistant using MQTT Auto-Discovery. It targets developers who prefer standard Python configuration over nested YAML, offering complete freedom to execute local shell commands while acting natively within the Home Assistant ecosystem.

By leveraging a purely declarative object-oriented structure via Python context managers, `desktop-agent` allows you to model your host's capabilities (like display sleep, audio sinks, locks, and scripts) as fully managed entities mapped directly to Home Assistant.

## 🛠️ Core Philosophy

### Made by a Developer for Developers

* **Pure Python Context DSL:** Zero YAML configuration needed for defining your entities. Your `config.py` uses `contextvars` to dynamically register your Shell components as they are instantiated.
* **Native MQTT Auto-Discovery:** Inherits core bindings from the `haad-mqtt-autodiscovery` library, meaning entities seamlessly pop up in Home Assistant without tedious UI helpers or HA restarts.
* **Non-Blocking Shell Execution:** Utilizes `asyncio.create_subprocess_shell` under the hood. Firing off complex Bash one-liners (e.g. tracking media playback status) never blocks the event loop.
* **Independent & Decoupled:** Configured via a `.env` file, the daemon runs anywhere independently of your core `haad` setup, letting you track and control any workstation on your network.
* **Rich Observability:** Built-in Prometheus metrics server out-of-the-box (`/metrics`), tallying command execution success rates, execution counts, and MQTT traffic health.

## 📚 Documentation

The [docs](docs/README.md) describe the configuration and architecture in detail.

## 🚀 Getting Started

Setting up `desktop-agent` is as simple as installing any standard Python CLI application.

### 1. Installation

desktop-agent and its dependency `haad-mqtt-autodiscovery` are not on PyPI, so they are installed from GitHub.
Install the CLI with `uv`:

```bash
uv tool install --no-sources git+https://github.com/haad-org/haad-desktop-agent.git
```

`--no-sources` is required: without it, uv looks for `haad-mqtt-autodiscovery` next to the repository, where it lives
during development. Upgrade with `uv tool upgrade desktop-agent`.

Once the configuration below is in place, run the agent as a systemd user service (started with your graphical
session, restarted when it fails):

```bash
desktop-agent install-service -c config.py
journalctl --user -u desktop-agent -f
```

The service is part of `graphical-session.target`, so the shell commands can reach the desktop. Desktop environments
like GNOME or KDE start that target themselves. Window managers like i3 don't: export the session's environment and
start a target bound to it from the autostart, e.g. with an `i3-session.target` containing
`BindsTo=graphical-session.target`:

```
exec --no-startup-id systemctl --user import-environment DISPLAY XAUTHORITY && systemctl --user start i3-session.target
```

### 2. Configuration (`.env`)

Create a `.env` file in the directory you start the agent from (for the service of `install-service`: the directory of the config file) to provide your MQTT Broker credentials:

```env
MQTT_BROKER=192.168.1.50
MQTT_PORT=1883
MQTT_USER=homeassistant
MQTT_PW=your_secure_password
```

### 3. Your `config.py` DSL

Define your desktop components inside a pure Python file using the `DesktopAgent` context manager. You can use our pre-built Shell components to poll or push shell execution directly into HA Entities.

```python
# config.py
from desktop_agent import DesktopAgent
from desktop_agent.components.shell import ShellButton, ShellSwitch, ShellNumber, ShellSensor

with DesktopAgent(
    device_name="MyWorkstation", 
    metrics_port=8000
) as agent:

    # Automatically fires this shell command when pressed in Home Assistant
    ShellButton(
        identifier="media_play", name="Media Play",
        icon="mdi:play", command="sysctrl media play"
    )
    
    # Exposes a bidirectional Switch to HA, polling state locally
    ShellSwitch(
        identifier="displays_awake", name="Displays Awake",
        icon="mdi:monitor-screenshot", poll_interval=1.0,
        command_on="sysctrl display wakeup",
        command_off="sysctrl display sleep",
        command_state="sysctrl display awake"
    )

    # Exposes a read-only text sensor polling the current audio sink
    ShellSensor(
        identifier="active_sink", name="Active Audio Sink",
        icon="mdi:headphones", poll_interval=5.0,
        command="sysctrl audio sink active -c description"
    )
```

Commands are split like a shell does, but **never run through one**: pipes, `&&`, `;` and
redirects are rejected when the config loads, and `{value}` of a number or text entity is always a
single argument. A switch is on when the command prints one of `state_on` (default `true`, `on`,
`yes`, `1`), so a `| grep` is not needed.

#### Streaming instead of polling

If the command can stream (`--watch` of [system-control](https://github.com/markusressel/system-control)),
pass `watch=True`. The command is started once with `--watch` appended and every line it prints is a
new state, so changes arrive at once and nothing is spawned per update. The command is polled only
while the stream is down, and the stream is restarted with a backoff.

```python
ShellNumber(
    identifier="volume", name="Volume", unit_of_measurement="%",
    command_state="sysctrl audio volume", command_set="sysctrl audio volume set {value}",
    watch=True,
)
```

### 4. Bootstrapping via CLI

Start the daemon using the bundled `click` CLI runner:

```bash
desktop-agent run -c config.py
```

`desktop-agent` will dynamically load your DSL, expose your Prometheus metrics on `:8000`, connect to MQTT, publish the Home Assistant Auto-Discovery configuration, and securely spool up the async subprocess routines!

## ✨ Key Features

### 1. `haad-mqtt-autodiscovery` Abstraction
All `Shell*` components map back to pure, decoupled Auto-Discovery models from `haad-mqtt-autodiscovery`.
This means they adhere strictly to Home Assistant specification while shielding you from the underlying JSON formatting. 

### 2. Built-in Prometheus Metrics
When deploying daemons across multiple client laptops, observability is critical. `desktop-agent` natively instruments:
- `desktop_mqtt_rx_total` / `desktop_mqtt_tx_total`
- `desktop_mqtt_connection_status`
- `desktop_command_executions_total` (tagged by `command_type` and `status`)
