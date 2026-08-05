from prometheus_client import Counter, Gauge

# Network metrics
mqtt_rx_total = Counter("desktop_mqtt_rx_total", "Total MQTT messages received")
mqtt_tx_total = Counter("desktop_mqtt_tx_total", "Total MQTT messages sent")
mqtt_connection_status = Gauge("desktop_mqtt_connection_status", "MQTT broker connection status (1=connected, 0=disconnected)", ["broker"])

# We can also track command execution metrics
command_executions_total = Counter("desktop_command_executions_total", "Total shell commands executed", ["command_type", "status"])
