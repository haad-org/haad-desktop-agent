import asyncio
import random
import time
from typing import Callable, Any, Sequence, Union

from desktop_agent.commands import (
    CommandResult, parse_command, run_command, stream_lines, with_value,
)
from desktop_agent.components import ComponentMixin
from desktop_agent.components.polling import PollingMixin
from desktop_agent.metrics import command_executions_total
from haad_mqtt_autodiscovery import MQTTDevice, EntityCategory
from haad_mqtt_autodiscovery.entity.button import MQTTButton
from haad_mqtt_autodiscovery.entity.number import MQTTNumber
from haad_mqtt_autodiscovery.entity.sensor import MQTTSensor
from haad_mqtt_autodiscovery.entity.switch import MQTTSwitch
from haad_mqtt_autodiscovery.entity.text import MQTTText

DEFAULT_ON_VALUES = ("true", "on", "yes", "1")

# a stream that ends is started again, after this long (doubling up to the maximum)
STREAM_RESTART_DELAY = 1.0
STREAM_MAX_RESTART_DELAY = 30.0
# the delay is lengthened by up to this fraction, randomly
STREAM_RESTART_JITTER = 0.5
# a stream that lived this long is considered healthy, the next restart is quick again
STREAM_HEALTHY_AFTER = 60.0


class ShellCommandMixin:
    """Running commands of an entity, with metrics and logging."""

    async def _run(self, argv: list[str], command_type: str) -> CommandResult:
        result = await run_command(argv)
        status = "success" if result.ok else "error"
        command_executions_total.labels(command_type=command_type, status=status).inc()
        if not result.ok:
            self.logger.error(f"Command failed (code {result.returncode}): {argv}\n{result.stderr.strip()}")  # type: ignore[attr-defined]
        return result


class ShellStateMixin(ShellCommandMixin, PollingMixin):
    """
    Entities whose state is the output of a command.

    The state is polled every poll_interval. With watch=True the command is started once with
    --watch appended and every line it prints is a new state: updates arrive immediately and
    nothing is spawned per update. Polling is only used for the time a stream is down.
    """

    command_state: list[str]
    watch: bool = False
    state_command_type: str = "state"

    async def _apply_state(self, text: str) -> None:
        raise NotImplementedError

    async def update(self):
        result = await self._run(self.command_state, self.state_command_type)
        if not result.ok:
            return
        text = result.text
        if not result.stdout.strip() and text and not getattr(self, "_warned_stderr", False):
            self.logger.warning(  # type: ignore[attr-defined]
                f"Command {self.command_state} returned empty stdout but printed to stderr. "
                "Using stderr as fallback. This warning is only logged once."
            )
            self._warned_stderr = True
        await self._apply_state(text)

    async def start_polling(self):
        if not self.watch:
            await super().start_polling()
            return
        await self._watch_forever()

    async def _watch_forever(self):
        argv = [*self.command_state, "--watch"]
        delay = STREAM_RESTART_DELAY
        while True:
            started = time.monotonic()
            try:
                async with stream_lines(argv) as lines:
                    async for line in lines:
                        try:
                            await self._apply_state(line.strip())
                        except Exception as e:
                            self.logger.error(f"Error applying state {line!r}: {e}", exc_info=True)  # type: ignore[attr-defined]
            except OSError as e:
                self.logger.error(f"Could not start {argv}: {e}")  # type: ignore[attr-defined]

            if time.monotonic() - started > STREAM_HEALTHY_AFTER:
                delay = STREAM_RESTART_DELAY
            self.logger.warning(f"Stream {argv} ended, restarting in {delay:.0f}s")  # type: ignore[attr-defined]
            command_executions_total.labels(command_type=f"{self.state_command_type}_stream", status="restart").inc()

            # do not show a stale value while there is no stream
            try:
                await self.update()
            except Exception as e:
                self.logger.error(f"Error updating entity: {e}", exc_info=True)  # type: ignore[attr-defined]
            # all streams end together when the daemon restarts: do not start them together again
            await asyncio.sleep(delay * random.uniform(1.0, 1.0 + STREAM_RESTART_JITTER))
            delay = min(delay * 2, STREAM_MAX_RESTART_DELAY)


class ShellButton(ShellCommandMixin, ComponentMixin, MQTTButton):
    def __init__(
        self,
        identifier: str,
        name: str,
        command: str | Sequence[str],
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
        self.command = parse_command(command)
        self._register_with_agent()

    async def handle_command(self, payload: str):
        # Fire and forget the command
        asyncio.create_task(self._run(self.command, "button"))


class ShellSwitch(ShellStateMixin, MQTTSwitch):
    state_command_type = "switch_state"

    def __init__(
        self,
        identifier: str,
        name: str,
        command_on: str | Sequence[str],
        command_off: str | Sequence[str],
        command_state: str | Sequence[str],
        poll_interval: float = 1.0,
        watch: bool = False,
        state_on: Sequence[str] = DEFAULT_ON_VALUES,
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
        self.command_on = parse_command(command_on)
        self.command_off = parse_command(command_off)
        self.command_state = parse_command(command_state)
        self.poll_interval = poll_interval
        self.watch = watch
        self.state_on = tuple(v.lower() for v in state_on)
        self._warned_stderr = False
        self._register_with_agent()

    async def _apply_state(self, text: str) -> None:
        await self._publish_state("ON" if text.strip().lower() in self.state_on else "OFF")

    async def handle_command(self, payload: str):
        on = payload.upper() == "ON"
        await self._run(self.command_on if on else self.command_off, "switch_set")
        await self._publish_state("ON" if on else "OFF")


def number_argument(value: float) -> str:
    """
    A number as the argument of a command: a whole number without a fraction ("43", not "43.0"), as commands that
    take integers reject "43.0" (e.g. `sysctrl audio volume set`), others as they are ("42.5").
    """
    return str(int(value)) if value.is_integer() else str(value)


class ShellNumber(ShellStateMixin, MQTTNumber):
    state_command_type = "number_state"

    def __init__(
        self,
        identifier: str,
        name: str,
        command_state: str | Sequence[str],
        command_set: str | Sequence[str],
        poll_interval: float = 1.0,
        watch: bool = False,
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
        self.command_state = parse_command(command_state)
        self.command_set = parse_command(command_set)
        self.poll_interval = poll_interval
        self.watch = watch
        self.value_template = value_template
        self.command_template = command_template
        self._warned_stderr = False
        self._register_with_agent()

    async def _apply_state(self, text: str) -> None:
        try:
            val = float(text.replace(",", "."))
        except ValueError:
            # e.g. an empty line when there is nothing to report
            return
        if self.value_template:
            val = self.value_template(val)
        await self.set_state(val)

    async def handle_command(self, payload: str):
        # a number is the only thing that may become part of a command
        try:
            value = float(payload)
        except ValueError:
            self.logger.error(f"Ignoring non numeric value {payload!r}")
            return
        if self.command_template:
            value = self.command_template(value)

        await self._run(with_value(self.command_set, number_argument(value)), "number_set")
        await self._publish_state(payload)


class ShellTextSensor(ShellStateMixin, MQTTText):
    state_command_type = "text_state"

    def __init__(
        self,
        identifier: str,
        name: str,
        command_state: str | Sequence[str],
        command_set: str | Sequence[str],
        poll_interval: float = 1.0,
        watch: bool = False,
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
        self.command_state = parse_command(command_state)
        self.command_set = parse_command(command_set)
        self.poll_interval = poll_interval
        self.watch = watch
        self._warned_stderr = False
        self._register_with_agent()

    async def _apply_state(self, text: str) -> None:
        await self._publish_state(text)

    async def handle_command(self, payload: str):
        # the text is one argument, whatever it contains
        await self._run(with_value(self.command_set, payload), "text_set")
        await self._publish_state(payload)


class ShellSensor(ShellStateMixin, MQTTSensor):
    state_command_type = "sensor"

    def __init__(
        self,
        identifier: str,
        name: str,
        command: str | Sequence[str],
        poll_interval: float = 1.0,
        watch: bool = False,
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
        self.command_state = parse_command(command)
        self.poll_interval = poll_interval
        self.watch = watch
        self.value_template = value_template
        self._warned_stderr = False
        self._register_with_agent()

    async def _apply_state(self, text: str) -> None:
        if self.value_template:
            text = str(self.value_template(text))
        await self._publish_state(text)
