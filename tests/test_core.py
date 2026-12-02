import os

from desktop_agent.core import DesktopAgent


def test_reads_the_env_file_of_the_working_directory(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("MQTT_BROKER=broker.example\nMQTT_PORT=1884\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MQTT_BROKER", raising=False)
    monkeypatch.delenv("MQTT_PORT", raising=False)

    agent = DesktopAgent(device_name="Test")

    assert agent.broker_host == "broker.example"
    assert agent.broker_port == 1884
    os.environ.pop("MQTT_BROKER", None)
    os.environ.pop("MQTT_PORT", None)
