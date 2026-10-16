import asyncio
import os
import re
import struct
import time
from pathlib import Path

from desktop_agent.components import ComponentMixin
from haad_mqtt_autodiscovery import MQTTDevice
from haad_mqtt_autodiscovery.entity.binary_sensor import MQTTBinarySensor

PROC_INPUT_DEVICES = Path("/proc/bus/input/devices")
DEV_INPUT = Path("/dev/input")

# how often the device list is read again, to pick up devices that were plugged in
DEVICE_SCAN_INTERVAL = 5.0

# struct input_event on 64 bit: struct timeval (two longs), type, code, value
INPUT_EVENT = struct.Struct("llHHi")
EV_SYN = 0x00
EV_KEY = 0x01
EV_REL = 0x02
EV_ABS = 0x03
# key presses, mouse movement and touchpads: not EV_SYN, EV_MSC (sent along with key presses anyway), EV_LED, ...
ACTIVITY_EVENT_TYPES = frozenset({EV_KEY, EV_REL, EV_ABS})


def find_input_devices(proc_input_devices: str) -> list[str]:
    """
    The event devices of the keyboards and mice, from the content of /proc/bus/input/devices.

    Every pointer device has a "mouse" handler and real keyboards have LEDs (caps lock, ...). That leaves out power
    buttons, hotkeys and the media keys of Bluetooth headphones, which are pressed away from the desk as well.
    """
    devices = []
    for block in proc_input_devices.split("\n\n"):
        handlers_line = next((line for line in block.splitlines() if line.startswith("H: Handlers=")), None)
        if handlers_line is None:
            continue
        handlers = handlers_line.removeprefix("H: Handlers=").split()
        if not any(handler.startswith("mouse") or handler == "leds" for handler in handlers):
            continue
        devices += [handler for handler in handlers if re.fullmatch(r"event\d+", handler)]
    return devices


def contains_activity(data: bytes) -> bool:
    usable = len(data) - len(data) % INPUT_EVENT.size
    return any(
        event_type in ACTIVITY_EVENT_TYPES
        for _, _, event_type, _, _ in INPUT_EVENT.iter_unpack(data[:usable])
    )


class InputActivitySensor(ComponentMixin, MQTTBinarySensor):
    """
    ON while the keyboard or a mouse is used: on every input, and until there was none for idle_timeout seconds.

    Reads the input events of the devices directly, so the user needs to be in the "input" group. Publishes only the
    changes between active and idle, not the events.
    """

    def __init__(
        self,
        identifier: str,
        name: str,
        idle_timeout: float = 60.0,
        namespace: str | None = None,
        icon: str | None = "mdi:keyboard",
        device: MQTTDevice | None = None,
        device_class: str | None = "presence",
        unique_id: str | None = None,
    ):
        namespace, device = self._resolve_context(namespace, device)
        super().__init__(
            namespace, identifier, name,
            icon=icon, device=device, device_class=device_class, unique_id=unique_id,
        )
        self.idle_timeout = idle_timeout
        self.proc_input_devices = PROC_INPUT_DEVICES
        self.dev_input = DEV_INPUT
        # the device name ("event3") -> its open file
        self._open_devices: dict[str, int] = {}
        # devices that could not be opened, so the error is only logged once
        self._failed_devices: set[str] = set()
        self._last_input = 0.0
        self._input = asyncio.Event()
        self._register_with_agent()

    async def start_polling(self):
        # the agent calls this on every connection to the broker, and cancels it when the connection is lost
        self._input = asyncio.Event()
        scanner = asyncio.create_task(self._scan_devices_forever())
        try:
            await self._publish_state("OFF")
            while True:
                await self._input.wait()
                await self._publish_state("ON")
                while (remaining := self._last_input + self.idle_timeout - time.monotonic()) > 0:
                    await asyncio.sleep(remaining)
                self._input.clear()
                await self._publish_state("OFF")
        finally:
            scanner.cancel()
            for name in list(self._open_devices):
                self._close_device(name)

    async def _scan_devices_forever(self):
        while True:
            try:
                self._update_devices()
            except Exception as e:
                self.logger.error(f"Error updating the input devices: {e}", exc_info=True)
            await asyncio.sleep(DEVICE_SCAN_INTERVAL)

    def _update_devices(self):
        wanted = set(find_input_devices(self.proc_input_devices.read_text()))
        for name in set(self._open_devices) - wanted:
            self._close_device(name)
        for name in wanted - set(self._open_devices):
            self._open_device(name)

    def _open_device(self, name: str):
        path = self.dev_input / name
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError as e:
            if name not in self._failed_devices:
                self.logger.error(f"Could not open {path} (is the user in the 'input' group?): {e}")
                self._failed_devices.add(name)
            return
        self._failed_devices.discard(name)
        self._open_devices[name] = fd
        asyncio.get_running_loop().add_reader(fd, self._read_device, name, fd)
        self.logger.info(f"Listening to {path}")

    def _close_device(self, name: str):
        fd = self._open_devices.pop(name)
        asyncio.get_running_loop().remove_reader(fd)
        os.close(fd)

    def _read_device(self, name: str, fd: int):
        try:
            data = os.read(fd, INPUT_EVENT.size * 64)
        except BlockingIOError:
            return
        except OSError as e:
            # e.g. unplugged: the next scan opens it again if it comes back
            self.logger.info(f"Stopped listening to {name}: {e}")
            self._close_device(name)
            return
        if contains_activity(data):
            self._last_input = time.monotonic()
            self._input.set()
