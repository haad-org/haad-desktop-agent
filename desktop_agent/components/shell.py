import subprocess
import asyncio
from haad_mqtt_autodiscovery.entity.button import MQTTButton
from haad_mqtt_autodiscovery.entity.switch import MQTTSwitch
from haad_mqtt_autodiscovery.entity.sensor import MQTTSensor
from haad_mqtt_autodiscovery.entity.number import MQTTNumber
from haad_mqtt_autodiscovery.entity.text import MQTTText

from desktop_agent.components import ComponentMixin
from desktop_agent.components.polling import PollingMixin


class ShellButton(ComponentMixin, MQTTButton):
    def __init__(self, command: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command = command

    async def handle_command(self, payload: str):
        # Fire and forget the shell command
        asyncio.create_task(self._run_command(self.command))
        
    async def _run_command(self, cmd: str):
        process = await asyncio.create_subprocess_shell(cmd)
        await process.communicate()


class ShellSwitch(PollingMixin, MQTTSwitch):
    def __init__(self, command_on: str, command_off: str, command_state: str, poll_interval: float = 1.0, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command_on = command_on
        self.command_off = command_off
        self.command_state = command_state
        self.poll_interval = poll_interval

    async def update(self):
        process = await asyncio.create_subprocess_shell(
            self.command_state, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await process.communicate()
        result = stdout.decode().strip().lower()
        if result == "true" or result == "on" or result == "yes" or result == "1":
            await self._publish_state("ON")
        else:
            await self._publish_state("OFF")

    async def handle_command(self, payload: str):
        if payload.upper() == "ON":
            await self._run_command(self.command_on)
            await self._publish_state("ON")
        else:
            await self._run_command(self.command_off)
            await self._publish_state("OFF")

    async def _run_command(self, cmd: str):
        process = await asyncio.create_subprocess_shell(cmd)
        await process.communicate()


class ShellNumber(PollingMixin, MQTTNumber):
    def __init__(self, command_state: str, command_set: str, poll_interval: float = 1.0, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command_state = command_state
        self.command_set = command_set
        self.poll_interval = poll_interval

    async def update(self):
        process = await asyncio.create_subprocess_shell(
            self.command_state, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await process.communicate()
        try:
            val = float(stdout.decode().strip())
            await self._publish_state(str(val))
        except ValueError:
            pass

    async def handle_command(self, payload: str):
        cmd = self.command_set.replace("{value}", payload)
        process = await asyncio.create_subprocess_shell(cmd)
        await process.communicate()
        await self._publish_state(payload)


class ShellTextSensor(PollingMixin, MQTTSensor):
    def __init__(self, command: str, poll_interval: float = 1.0, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command = command
        self.poll_interval = poll_interval

    async def update(self):
        process = await asyncio.create_subprocess_shell(
            self.command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await process.communicate()
        await self._publish_state(stdout.decode().strip())
