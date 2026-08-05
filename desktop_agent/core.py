import asyncio
import logging
from typing import List, Optional
import aiomqtt
import json
from contextvars import ContextVar

from haad_mqtt_autodiscovery.entity import MQTTEntity

_ACTIVE_AGENT: ContextVar[Optional["DesktopAgent"]] = ContextVar("_ACTIVE_AGENT", default=None)
_LOGGER = logging.getLogger("desktop_agent")

class DesktopMQTTManager:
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
            # Subscribe to command topics
            if hasattr(entity, 'command_topic') and hasattr(entity, 'handle_command'):
                await self.client.subscribe(entity.command_topic)

    async def set_state(self, entity: MQTTEntity, state: str) -> None:
        await self.client.publish(topic=entity.state_topic, payload=state, retain=True)

    async def set_attributes(self, entity: MQTTEntity, attributes: str) -> None:
        await self.client.publish(topic=entity.json_attributes_topic, payload=attributes, retain=True)


class DesktopAgent:
    def __init__(self, broker_host: str, device_name: str, broker_port: int = 1883):
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.device_name = device_name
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
        _LOGGER.info(f"Starting desktop-agent for '{self.device_name}' connecting to {self.broker_host}:{self.broker_port}")
        
        while True:
            try:
                async with aiomqtt.Client(hostname=self.broker_host, port=self.broker_port) as client:
                    _LOGGER.info("Connected to MQTT broker!")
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
                        topic = message.topic.value
                        payload = message.payload.decode()
                        # Route incoming command to the right entity
                        for entity in self.entities:
                            if hasattr(entity, "command_topic") and entity.command_topic == topic:
                                if hasattr(entity, "handle_command"):
                                    await entity.handle_command(payload)
                                    
            except aiomqtt.MqttError as error:
                _LOGGER.warning(f"MQTT Error: {error}. Reconnecting in 5 seconds...")
                await asyncio.sleep(5)
                
    def run(self):
        logging.basicConfig(level=logging.INFO)
        asyncio.run(self.run_async())

def get_active_agent() -> Optional[DesktopAgent]:
    return _ACTIVE_AGENT.get()
