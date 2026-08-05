import asyncio
import logging
import socket
import os
from typing import List, Optional
import aiomqtt
import json
import re
import click
from contextvars import ContextVar
from prometheus_client import start_http_server

from haad_mqtt_autodiscovery.entity import MQTTEntity, MQTTManagerProtocol
from haad_mqtt_autodiscovery import MQTTDevice
from desktop_agent.metrics import mqtt_rx_total, mqtt_tx_total, mqtt_connection_status
from desktop_agent.log import setup_logging
from desktop_agent.mqtt import DesktopMQTTClient
from desktop_agent.utils import get_local_ip

_ACTIVE_AGENT: ContextVar[Optional["DesktopAgent"]] = ContextVar("_ACTIVE_AGENT", default=None)
_LOGGER = logging.getLogger("desktop_agent")


class DesktopAgent:
    def __init__(
        self, 
        device_name: str, 
        broker_host: Optional[str] = None, 
        broker_port: Optional[int] = None, 
        metrics_port: int = 8000, 
        username: Optional[str] = None, 
        password: Optional[str] = None,
        area: Optional[str] = None,
        namespace: Optional[str] = None
    ):
        self.metrics_port = metrics_port
        self.device_name = device_name
        self.area = area
        
        # Ensure a clean slug for the device ID so it doesn't duplicate
        slug = re.sub(r'[\s\-]+', '_', device_name.lower())
        slug = re.sub(r'[^a-z0-9_]', '', slug)
        
        self.namespace = namespace if namespace is not None else slug
        
        self.device = MQTTDevice(
            identifiers=[f"desktop_agent_{slug}"],
            name=device_name,
            manufacturer="desktop-agent",
            model="Client Node",
            suggested_area=area
        )
        
        self.mqtt_client = self._create_mqtt_client(broker_host, broker_port, username, password)
        
        self._loop_task = None
        self._token = None

    def _create_mqtt_client(
        self, 
        broker_host: Optional[str], 
        broker_port: Optional[int], 
        username: Optional[str], 
        password: Optional[str]
    ) -> DesktopMQTTClient:
        from dotenv import load_dotenv
        load_dotenv()
        
        resolved_host = broker_host or os.environ.get("MQTT_BROKER", "localhost")
        resolved_port = broker_port if broker_port is not None else int(os.environ.get("MQTT_PORT", 1883))
        resolved_user = username or os.environ.get("MQTT_USER")
        resolved_pass = password or os.environ.get("MQTT_PW")
        
        self.broker_host = resolved_host
        self.broker_port = resolved_port
        
        return DesktopMQTTClient(resolved_host, resolved_port, resolved_user, resolved_pass)

    def __enter__(self):
        self._token = _ACTIVE_AGENT.set(self)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._token:
            _ACTIVE_AGENT.reset(self._token)

    def add(self, entity: MQTTEntity):
        self.mqtt_client.register(entity)
        _LOGGER.info(f"Registered entity: {entity.name} ({entity.unique_id})")

    async def run_async(self):
        banner = r"""haad-desktop-agent"""
        click.secho(banner, fg="cyan", bold=True)
        _LOGGER.info(f"Starting desktop-agent for '{self.device_name}' connecting to MQTT broker at: {self.broker_host}:{self.broker_port} ...")
        start_http_server(self.metrics_port)
        
        local_ip = get_local_ip()
        _LOGGER.info(f"Prometheus metrics exposed at http://{local_ip}:{self.metrics_port}")
        
        await self.mqtt_client.connect_and_loop()
                
    def run(self, log_level: int = logging.INFO):
        setup_logging(level=log_level)
        asyncio.run(self.run_async())

def get_active_agent() -> Optional[DesktopAgent]:
    return _ACTIVE_AGENT.get()
