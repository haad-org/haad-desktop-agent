# Configuration

An agent is configured in a Python file (e.g. `config_silver.py`) and started with `desktop-agent run -c <file>`.
Everything created inside the `with DesktopAgent(...)` block belongs to that agent: entities attach themselves to it
through a context variable, so they need no explicit registration.

```python
from desktop_agent.core import DesktopAgent
from desktop_agent.components.shell import ShellSwitch

with DesktopAgent(device_name="Silver", area="Markus") as agent:
    ShellSwitch(
        identifier="audio_muted", name="Audio Muted",
        command_on="sysctrl audio volume mute",
        command_off="sysctrl audio volume unmute",
        command_state="sysctrl audio volume muted",
        watch=True,
    )
```

## `DesktopAgent`

| Parameter | Meaning |
|---|---|
| `device_name` | The name of the device in Home Assistant. Its slug is the MQTT namespace and part of every unique id. |
| `area` | The suggested area of the device in Home Assistant. |
| `broker_host`, `broker_port`, `username`, `password` | The MQTT broker. Default: `MQTT_BROKER`, `MQTT_PORT` (1883), `MQTT_USER`, `MQTT_PW` from the environment or a `.env` file. |
| `metrics_port` | The port of the Prometheus metrics (default 8000). |
| `namespace` | Overrides the namespace (default: the slug of `device_name`). |

## Shell components

All of them run commands without a shell (see [Commands](#commands)) and become one Home Assistant entity each.

| Component | Entity | What it does |
|---|---|---|
| `ShellButton` | button | Runs `command` when pressed. |
| `ShellSwitch` | switch | Runs `command_on` / `command_off`. On while `command_state` prints one of `state_on` (default `true`, `on`, `yes`, `1`). |
| `ShellNumber` | number | `command_state` prints the value, `command_set` sets it (`{value}` is replaced). `value_template` / `command_template` convert in both directions. Whole numbers are passed without a fraction (`43`, not `43.0`). |
| `ShellTextSensor` | text | `command_state` prints the text, `command_set` sets it (`{value}`). |
| `ShellSensor` | sensor | `command` prints the state, `value_template` can convert it. |

### Polling and watching

State commands are polled every `poll_interval` seconds (default 1). The entities of an agent start at random
offsets within that interval, so their commands don't all run at once.

With `watch=True` the state command is started once with `--watch` appended (as the `system-control` / `sysctrl`
commands support it). Every line it prints is a new state, so changes arrive immediately and nothing is spawned per
update. A stream that ends is started again with a backoff (1 s, doubling up to 30 s, with jitter). The state is polled
once in between so it is not stale.

### Commands

Commands are a string or a list of arguments. A string is split like a shell would, but it is **never run through a
shell**:
- Pipes, `&&`, `;` and redirects are rejected when the configuration loads.
- `{value}` is always one single argument, whatever it contains.
- A command is killed after 10 s.

Prefer `sysctrl` (the C client of system-control, about 1 ms per call) over `system-control`.

## Other components

| Component | Entity | What it does |
|---|---|---|
| `InputActivitySensor` | binary sensor | On while the keyboard or a mouse is used, until there was no input for `idle_timeout` seconds. Reads `/dev/input` directly, so the user must be in the `input` group. |
