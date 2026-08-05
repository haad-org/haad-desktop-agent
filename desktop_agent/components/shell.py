import subprocess
import asyncio
import os
from haad_mqtt_autodiscovery.entity.button import MQTTButton
from haad_mqtt_autodiscovery.entity.switch import MQTTSwitch
from haad_mqtt_autodiscovery.entity.sensor import MQTTSensor
from haad_mqtt_autodiscovery.entity.number import MQTTNumber
from haad_mqtt_autodiscovery.entity.text import MQTTText

from desktop_agent.components import ComponentMixin
from desktop_agent.components.polling import PollingMixin
from desktop_agent.metrics import command_executions_total

class ShellButton(ComponentMixin, MQTTButton):
    def __init__(self, command: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command = command

    async def handle_command(self, payload: str):
        # Fire and forget the shell command
        asyncio.create_task(self._run_command(self.command))
        
    async def _run_command(self, cmd: str):
        process = await asyncio.create_subprocess_shell(cmd, env=os.environ.copy(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"Command failed (code {process.returncode}): {cmd}\n{stderr.decode().strip()}")
        command_executions_total.labels(command_type="button", status=status).inc()


class ShellSwitch(PollingMixin, MQTTSwitch):
    def __init__(self, command_on: str, command_off: str, command_state: str, poll_interval: float = 1.0, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command_on = command_on
        self.command_off = command_off
        self.command_state = command_state
        self.poll_interval = poll_interval
        self._warned_stderr = False

    async def update(self):
        process = await asyncio.create_subprocess_shell(
            self.command_state, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=os.environ.copy()
        )
        stdout, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"State command failed (code {process.returncode}): {self.command_state}\n{stderr.decode().strip()}")
            command_executions_total.labels(command_type="switch_state", status=status).inc()
            return
        command_executions_total.labels(command_type="switch_state", status=status).inc()
        result = stdout.decode().strip()
        if not result and process.returncode == 0:
            result = stderr.decode().strip()
            if result and not self._warned_stderr:
                self.logger.warning(f"Command '{self.command_state}' returned empty stdout but printed to stderr. Using stderr as fallback. This warning is only logged once.")
                self._warned_stderr = True
        result = result.lower()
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
        process = await asyncio.create_subprocess_shell(cmd, env=os.environ.copy(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"Command failed (code {process.returncode}): {cmd}\n{stderr.decode().strip()}")
        command_executions_total.labels(command_type="switch_set", status=status).inc()


class ShellNumber(PollingMixin, MQTTNumber):
    def __init__(self, command_state: str, command_set: str, poll_interval: float = 1.0, value_template=None, command_template=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command_state = command_state
        self.command_set = command_set
        self.poll_interval = poll_interval
        self.value_template = value_template
        self.command_template = command_template
        self._warned_stderr = False

    async def update(self):
        process = await asyncio.create_subprocess_shell(
            self.command_state, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=os.environ.copy()
        )
        stdout, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"State command failed (code {process.returncode}): {self.command_state}\n{stderr.decode().strip()}")
            command_executions_total.labels(command_type="number_state", status=status).inc()
            return
        command_executions_total.labels(command_type="number_state", status=status).inc()
        try:
            out = stdout.decode().strip()
            if not out and process.returncode == 0:
                out = stderr.decode().strip()
                if out and not self._warned_stderr:
                    self.logger.warning(f"Command '{self.command_state}' returned empty stdout but printed to stderr. Using stderr as fallback. This warning is only logged once.")
                    self._warned_stderr = True
            val = float(out.replace(',', '.'))
            if self.value_template:
                val = self.value_template(val)
            await self.set_state(val)
        except ValueError:
            pass

    async def handle_command(self, payload: str):
        val_str = payload
        if self.command_template:
            try:
                val_str = str(self.command_template(float(payload)))
            except ValueError:
                pass
        cmd = self.command_set.replace("{value}", val_str)
        process = await asyncio.create_subprocess_shell(cmd, env=os.environ.copy(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"Command failed (code {process.returncode}): {cmd}\n{stderr.decode().strip()}")
        command_executions_total.labels(command_type="number_set", status=status).inc()
        await self._publish_state(payload)


class ShellTextSensor(PollingMixin, MQTTText):
    def __init__(self, command_state: str, command_set: str, poll_interval: float = 1.0, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command_state = command_state
        self.command_set = command_set
        self.poll_interval = poll_interval
        self._warned_stderr = False

    async def update(self):
        process = await asyncio.create_subprocess_shell(
            self.command_state, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=os.environ.copy()
        )
        stdout, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"State command failed (code {process.returncode}): {self.command_state}\n{stderr.decode().strip()}")
            command_executions_total.labels(command_type="text_state", status=status).inc()
            return
        command_executions_total.labels(command_type="text_state", status=status).inc()
        result = stdout.decode().strip()
        if not result and process.returncode == 0:
            result = stderr.decode().strip()
            if result and not self._warned_stderr:
                self.logger.warning(f"Command '{self.command_state}' returned empty stdout but printed to stderr. Using stderr as fallback. This warning is only logged once.")
                self._warned_stderr = True
        await self._publish_state(result)

    async def handle_command(self, payload: str):
        cmd = self.command_set.replace("{value}", payload)
        process = await asyncio.create_subprocess_shell(cmd, env=os.environ.copy(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"Command failed (code {process.returncode}): {cmd}\n{stderr.decode().strip()}")
        command_executions_total.labels(command_type="text_set", status=status).inc()
        await self._publish_state(payload)

class ShellSensor(PollingMixin, MQTTSensor):
    def __init__(self, command: str, poll_interval: float = 1.0, value_template=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.command = command
        self.poll_interval = poll_interval
        self.value_template = value_template
        self._warned_stderr = False

    async def update(self):
        process = await asyncio.create_subprocess_shell(
            self.command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=os.environ.copy()
        )
        stdout, stderr = await process.communicate()
        status = "success" if process.returncode == 0 else "error"
        if status == "error":
            self.logger.error(f"State command failed (code {process.returncode}): {self.command}\n{stderr.decode().strip()}")
            command_executions_total.labels(command_type="sensor", status=status).inc()
            return
        command_executions_total.labels(command_type="sensor", status=status).inc()
        result = stdout.decode().strip()
        if not result and process.returncode == 0:
            result = stderr.decode().strip()
            if result and not self._warned_stderr:
                self.logger.warning(f"Command '{self.command}' returned empty stdout but printed to stderr. Using stderr as fallback. This warning is only logged once.")
                self._warned_stderr = True
        if self.value_template:
            result = str(self.value_template(result))
        await self._publish_state(result)
