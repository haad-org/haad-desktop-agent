import asyncio
import os
from typing import Callable, Any, Union

from desktop_agent.components import ComponentMixin
from desktop_agent.components.polling import PollingMixin
from desktop_agent.metrics import command_executions_total
from haad_mqtt_autodiscovery import MQTTDevice, EntityCategory
from haad_mqtt_autodiscovery.entity.button import MQTTButton
from haad_mqtt_autodiscovery.entity.number import MQTTNumber
from haad_mqtt_autodiscovery.entity.sensor import MQTTSensor
from haad_mqtt_autodiscovery.entity.switch import MQTTSwitch
from haad_mqtt_autodiscovery.entity.text import MQTTText


class ShellButton(ComponentMixin, MQTTButton):
    def __init__(
        self,
        identifier: str,
        name: str,
        command: str,
        namespace: str | None = None,
        icon: str | None = None,
        entity_picture: str | None = None,
        device: MQTTDevice | None = None,
        unique_id: str | None = None,
        initial_state: str | None = None,
        entity_category: EntityCategory | None = None,
    ):
        namespace, device = self._resolve_context(namespace, device)
        super().__init__(
            namespace, identifier, name,
            icon=icon, entity_picture=entity_picture, device=device,
            unique_id=unique_id, initial_state=initial_state, entity_category=entity_category
        )
        self.command = command
        self._register_with_agent()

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
    def __init__(
        self,
        identifier: str,
        name: str,
        command_on: str,
        command_off: str,
        command_state: str,
        poll_interval: float = 1.0,
        namespace: str | None = None,
        icon: str | None = None,
        entity_picture: str | None = None,
        device: MQTTDevice | None = None,
        unique_id: str | None = None,
        initial_state: Union[str, bool] = False,
        entity_category: EntityCategory | None = None,
    ):
        namespace, device = self._resolve_context(namespace, device)
        super().__init__(
            namespace, identifier, name,
            icon=icon, entity_picture=entity_picture, device=device,
            unique_id=unique_id, initial_state=initial_state, entity_category=entity_category
        )
        self.command_on = command_on
        self.command_off = command_off
        self.command_state = command_state
        self.poll_interval = poll_interval
        self._warned_stderr = False
        self._register_with_agent()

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
    def __init__(
        self,
        identifier: str,
        name: str,
        command_state: str,
        command_set: str,
        poll_interval: float = 1.0,
        value_template: Callable[[float], float] = None,
        command_template: Callable[[float], float] = None,
        namespace: str = None,
        device: MQTTDevice = None,
        min_val: float = None,
        max_val: float = None,
        step: float = None,
        mode: str = None,
        unit_of_measurement: str = None,
        icon: str = None,
        entity_picture: str = None,
        unique_id: str = None,
        initial_state: float = None,
        entity_category: EntityCategory = None,
    ):
        namespace, device = self._resolve_context(namespace, device)
        super().__init__(
            namespace, identifier, name,
            device=device, min_val=min_val, max_val=max_val, step=step, mode=mode,
            unit_of_measurement=unit_of_measurement, icon=icon, entity_picture=entity_picture,
            unique_id=unique_id, initial_state=initial_state, entity_category=entity_category
        )
        self.command_state = command_state
        self.command_set = command_set
        self.poll_interval = poll_interval
        self.value_template = value_template
        self.command_template = command_template
        self._warned_stderr = False
        self._register_with_agent()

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
    def __init__(
        self,
        identifier: str,
        name: str,
        command_state: str,
        command_set: str,
        poll_interval: float = 1.0,
        namespace: str | None = None,
        device: MQTTDevice | None = None,
        unique_id: str | None = None,
        entity_category: EntityCategory | None = None,
        mode: str = "text"
    ):
        namespace, device = self._resolve_context(namespace, device)
        super().__init__(
            namespace, identifier, name,
            device=device, unique_id=unique_id, entity_category=entity_category, mode=mode
        )
        self.command_state = command_state
        self.command_set = command_set
        self.poll_interval = poll_interval
        self._warned_stderr = False
        self._register_with_agent()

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
    def __init__(
        self,
        identifier: str,
        name: str,
        command: str,
        poll_interval: float = 1.0,
        value_template: Callable[[str], Any] | None = None,
        namespace: str | None = None,
        device: MQTTDevice | None = None,
        device_class: str | None = None,
        unit_of_measurement: str | None = None,
        state_class: str | None = None,
        icon: str | None = None,
        entity_picture: str | None = None,
        unique_id: str | None = None
    ):
        namespace, device = self._resolve_context(namespace, device)
        super().__init__(
            namespace, identifier, name,
            device=device, device_class=device_class, unit_of_measurement=unit_of_measurement,
            state_class=state_class, icon=icon, entity_picture=entity_picture, unique_id=unique_id
        )
        self.command = command
        self.poll_interval = poll_interval
        self.value_template = value_template
        self._warned_stderr = False
        self._register_with_agent()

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
