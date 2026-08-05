import asyncio
import logging
import json
from typing import List, Optional

import aiomqtt
from haad_mqtt_autodiscovery.entity import MQTTEntity, MQTTManagerProtocol
from desktop_agent.metrics import mqtt_rx_total, mqtt_tx_total, mqtt_connection_status

_LOGGER = logging.getLogger("desktop_agent")

class DesktopMQTTClient(MQTTManagerProtocol):
    def __init__(self, broker_host: str, broker_port: int, username: Optional[str] = None, password: Optional[str] = None):
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.username = username
        self.password = password
        self.client: Optional[aiomqtt.Client] = None
        self.entities: List[MQTTEntity] = []

    def register(self, entity: MQTTEntity):
        self.entities.append(entity)
        entity.bind_manager(self)

    async def publish_discovery(self):
        if not self.client:
            return
        for entity in self.entities:
            payload = entity.get_discovery_payload().to_json()
            await self.client.publish(
                topic=entity.config_topic,
                payload=json.dumps(payload),
                retain=True
            )
            mqtt_tx_total.inc()
            
            if hasattr(entity, 'command_topic') and hasattr(entity, 'handle_command'):
                await self.client.subscribe(entity.command_topic)
            if hasattr(entity, 'state_topic') and hasattr(entity, 'handle_state_sync'):
                await self.client.subscribe(entity.state_topic)

    async def set_state(self, entity: MQTTEntity, state: str) -> None:
        if self.client:
            await self.client.publish(topic=entity.state_topic, payload=state, retain=True)
            mqtt_tx_total.inc()

    async def set_attributes(self, entity: MQTTEntity, attributes: str) -> None:
        if self.client:
            await self.client.publish(topic=entity.json_attributes_topic, payload=attributes, retain=True)
            mqtt_tx_total.inc()

    async def connect_and_loop(self):
        while True:
            polling_tasks = []
            try:
                async with aiomqtt.Client(
                    hostname=self.broker_host, 
                    port=self.broker_port, 
                    username=self.username, 
                    password=self.password
                ) as client:
                    self.client = client
                    _LOGGER.info("Connected to MQTT broker!")
                    mqtt_connection_status.labels(broker=self.broker_host).set(1)
                    
                    await self.publish_discovery()
                    
                    for entity in self.entities:
                        if hasattr(entity, "start_polling"):
                            polling_tasks.append(asyncio.create_task(entity.start_polling()))
                            
                    _LOGGER.info(f"All {len(self.entities)} entities registered and publishing!")

                    async for message in client.messages:
                        mqtt_rx_total.inc()
                        topic = getattr(message.topic, "value", str(message.topic))
                        payload = message.payload.decode() if isinstance(message.payload, bytes) else str(message.payload)
                        _LOGGER.debug(f"RX: {topic} -> {payload}")
                        
                        for entity in self.entities:
                            if hasattr(entity, 'command_topic') and topic == entity.command_topic:
                                if hasattr(entity, 'handle_command'):
                                    asyncio.create_task(entity.handle_command(payload))
                            elif hasattr(entity, 'state_topic') and topic == entity.state_topic:
                                if hasattr(entity, 'handle_state_sync'):
                                    asyncio.create_task(entity.handle_state_sync(payload))
                                    
            except aiomqtt.MqttError as error:
                self.client = None
                mqtt_connection_status.labels(broker=self.broker_host).set(0)
                _LOGGER.warning(f"MQTT Error: {error}. Reconnecting in 5 seconds...")
                
                # Cancel polling tasks when disconnected to avoid leaking tasks on reconnect
                for task in polling_tasks:
                    task.cancel()
                    
                await asyncio.sleep(5)
