import asyncio
import logging
import socket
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

_ACTIVE_AGENT: ContextVar[Optional["DesktopAgent"]] = ContextVar("_ACTIVE_AGENT", default=None)
_LOGGER = logging.getLogger("desktop_agent")

class DesktopMQTTManager(MQTTManagerProtocol):
    def __init__(self, broker_host: str, broker_port: int, client: aiomqtt.Client):
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.client = client
        self.entities: List[MQTTEntity] = []

    async def register(self, entity: MQTTEntity):
        self.entities.append(entity)
        entity.bind_manager(self)

    async def publish_discovery(self):
        for entity in self.entities:
            payload = entity.get_discovery_payload().to_json()
            await self.client.publish(
                topic=entity.config_topic,
                payload=json.dumps(payload),
                retain=True
            )
            mqtt_tx_total.inc()
            # Subscribe to command topics
            if hasattr(entity, 'command_topic') and hasattr(entity, 'handle_command'):
                await self.client.subscribe(entity.command_topic)
            # Subscribe to state topics for caching
            if hasattr(entity, 'state_topic') and hasattr(entity, 'handle_state_sync'):
                await self.client.subscribe(entity.state_topic)

    async def set_state(self, entity: MQTTEntity, state: str) -> None:
        await self.client.publish(topic=entity.state_topic, payload=state, retain=True)
        mqtt_tx_total.inc()

    async def set_attributes(self, entity: MQTTEntity, attributes: str) -> None:
        await self.client.publish(topic=entity.json_attributes_topic, payload=attributes, retain=True)
        mqtt_tx_total.inc()


class DesktopAgent:
    def __init__(
        self, 
        broker_host: str, 
        device_name: str, 
        broker_port: int = 1883, 
        metrics_port: int = 8000, 
        username: Optional[str] = None, 
        password: Optional[str] = None,
        area: Optional[str] = None
    ):
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.metrics_port = metrics_port
        self.username = username
        self.password = password
        self.device_name = device_name
        self.area = area
        
        # Ensure a clean slug for the device ID so it doesn't duplicate
        slug = re.sub(r'[\s\-]+', '_', device_name.lower())
        slug = re.sub(r'[^a-z0-9_]', '', slug)
        
        self.device = MQTTDevice(
            identifiers=[f"desktop_agent_{slug}"],
            name=device_name,
            manufacturer="desktop-agent",
            model="Client Node",
            suggested_area=area
        )
        
        self.entities: List[MQTTEntity] = []
        self._loop_task = None
        self._token = None

    def __enter__(self):
        self._token = _ACTIVE_AGENT.set(self)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._token:
            _ACTIVE_AGENT.reset(self._token)

    def add(self, entity: MQTTEntity):
        self.entities.append(entity)
        _LOGGER.info(f"Registered entity: {entity.name} ({entity.unique_id})")

    async def run_async(self):
        banner = r"""
    ____            __    __                           ___                    __ 
   / __ \___  _____/ /___/ /_____  ____        ____   /   |  ____ ____  ____/ /_
  / / / / _ \/ ___/ __/ __  / __ \/ __ \______/ __ \ / /| | / __ `/ _ \/ __ \ __/
 / /_/ /  __(__  ) /_/ /_/ / /_/ / /_/ /_____/ /_/ // ___ |/ /_/ /  __/ / / / /_ 
/_____/\___/____/\__/\__,_/\____/ .___/      \__,_//_/  |_|\__, /\___/_/ /_/\__/ 
                               /_/                        /____/                 
"""
        click.secho(banner, fg="cyan", bold=True)
        _LOGGER.info(f"Starting desktop-agent for '{self.device_name}' connecting to {self.broker_host}:{self.broker_port}")
        start_http_server(self.metrics_port)
        
        # Get local IP for nicer display
        local_ip = "127.0.0.1"
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()
        except Exception:
            pass
            
        _LOGGER.info(f"Prometheus metrics exposed at http://{local_ip}:{self.metrics_port}")
        
        while True:
            try:
                async with aiomqtt.Client(
                    hostname=self.broker_host, 
                    port=self.broker_port, 
                    username=self.username, 
                    password=self.password
                ) as client:
                    _LOGGER.info("Connected to MQTT broker!")
                    mqtt_connection_status.labels(broker=self.broker_host).set(1)
                    manager = DesktopMQTTManager(self.broker_host, self.broker_port, client)
                    
                    for entity in self.entities:
                        await manager.register(entity)

                    await manager.publish_discovery()
                    
                    # Start polling tasks for all polling entities
                    tasks = []
                    for entity in self.entities:
                        if hasattr(entity, "start_polling"):
                            tasks.append(asyncio.create_task(entity.start_polling()))
                            
                    _LOGGER.info("All entities registered and publishing!")

                    async for message in client.messages:
                        mqtt_rx_total.inc()
                        topic = getattr(message.topic, "value", str(message.topic))
                        payload = message.payload.decode() if isinstance(message.payload, bytes) else str(message.payload)
                        _LOGGER.debug(f"RX: {topic} -> {payload}")
                        
                        # Route incoming command to the right entity
                        for entity in self.entities:
                            if hasattr(entity, 'command_topic') and topic == entity.command_topic:
                                if hasattr(entity, 'handle_command'):
                                    asyncio.create_task(entity.handle_command(payload))
                            elif hasattr(entity, 'state_topic') and topic == entity.state_topic:
                                if hasattr(entity, 'handle_state_sync'):
                                    asyncio.create_task(entity.handle_state_sync(payload))
                                    
            except aiomqtt.MqttError as error:
                mqtt_connection_status.labels(broker=self.broker_host).set(0)
                _LOGGER.warning(f"MQTT Error: {error}. Reconnecting in 5 seconds...")
                await asyncio.sleep(5)
                
    def run(self):
        setup_logging(level=logging.INFO)
        asyncio.run(self.run_async())

def get_active_agent() -> Optional[DesktopAgent]:
    return _ACTIVE_AGENT.get()
