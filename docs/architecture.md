# Architecture

```mermaid
graph TD
    Config[config.py] -- "with DesktopAgent() as agent" --> Agent[DesktopAgent]
    Config -- creates --> Entities[Entities: Shell*, InputActivitySensor]
    Entities -- register via the context variable --> Agent
    Agent -- runs --> MQTT[MQTT client: discovery, states, commands]
    MQTT <--> Broker[MQTT broker / Home Assistant]
```

## Entities

Entities are `haad-mqtt-autodiscovery` entities (`MQTTSwitch`, `MQTTNumber`, ...) combined with a desktop-agent mixin
that does the work (`ShellStateMixin`, `PollingMixin`, ...). `ComponentMixin` fills in the namespace and device of
the active agent and registers the entity with it.

On every connection to the broker the MQTT client:
1. publishes the discovery payloads (retained), and subscribes to the command topics,
2. starts `start_polling()` of every entity that has one (polling, watching a stream, reading input devices),
3. hands incoming commands to `handle_command()` of the entity.

When the connection is lost, the polling tasks are cancelled and everything starts again after reconnecting (5 s).

## Metrics

A Prometheus exporter runs on `metrics_port` (default 8000):

| Metric | Meaning |
|---|---|
| `desktop_mqtt_rx_total` | MQTT messages received |
| `desktop_mqtt_tx_total` | MQTT messages published (discovery, states) |
| `desktop_mqtt_connection_status` | 1 while connected to the broker |
| `desktop_command_executions_total` | Commands run, by `command_type` and `status` |
