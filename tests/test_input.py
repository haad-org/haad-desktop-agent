import asyncio
import os

from desktop_agent.components import input as input_component
from desktop_agent.components.input import (
    EV_KEY, EV_REL, EV_SYN, INPUT_EVENT, InputActivitySensor, contains_activity, find_input_devices,
)

PROC_INPUT_DEVICES = """\
I: Bus=0019 Vendor=0000 Product=0001 Version=0000
N: Name="Power Button"
H: Handlers=kbd event0

I: Bus=0003 Vendor=046d Product=4082 Version=0111
N: Name="Logitech G602"
H: Handlers=sysrq kbd leds event3 mouse1

I: Bus=0003 Vendor=046d Product=408a Version=0111
N: Name="Logitech MX Keys"
H: Handlers=sysrq kbd leds event4 mouse2

I: Bus=0000 Vendor=0000 Product=0000 Version=0000
N: Name="HDA ATI HDMI HDMI/DP,pcm=3"
H: Handlers=event6

I: Bus=0005 Vendor=0000 Product=0000 Version=0000
N: Name="soundcore Liberty 4 Pro (AVRCP)"
H: Handlers=kbd event20
"""


def event(event_type: int, code: int = 0, value: int = 0) -> bytes:
    return INPUT_EVENT.pack(0, 0, event_type, code, value)


def test_finds_only_keyboards_and_mice():
    assert find_input_devices(PROC_INPUT_DEVICES) == ["event3", "event4"]


def test_finds_a_mouse_without_keys():
    proc = 'N: Name="Some Mouse"\nH: Handlers=mouse0 event7\n'
    assert find_input_devices(proc) == ["event7"]


def test_activity_is_keys_and_movement_only():
    assert contains_activity(event(EV_KEY, 30, 1) + event(EV_SYN))
    assert contains_activity(event(EV_REL, 0, 5))
    assert not contains_activity(event(EV_SYN))
    assert not contains_activity(b"")


class FakeManager:
    def __init__(self):
        self.published = []

    async def set_state(self, entity, state):
        self.published.append(state)


def make_sensor(tmp_path, idle_timeout):
    # the sensor opens the device by its name: a FIFO stands in for it
    fifo = tmp_path / "event3"
    os.mkfifo(fifo)
    (tmp_path / "devices").write_text('N: Name="Mouse"\nH: Handlers=mouse0 event3\n')

    sensor = InputActivitySensor(namespace="silver", identifier="user_active", name="User Active", idle_timeout=idle_timeout)
    sensor.proc_input_devices = tmp_path / "devices"
    sensor.dev_input = tmp_path
    manager = FakeManager()
    sensor.bind_manager(manager)
    return sensor, manager, fifo


async def wait_for(condition, timeout=2.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not condition():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.01)


def test_on_with_input_and_off_after_the_idle_timeout(tmp_path):
    sensor, manager, fifo = make_sensor(tmp_path, idle_timeout=0.2)

    async def run():
        task = asyncio.create_task(sensor.start_polling())
        await wait_for(lambda: manager.published == ["OFF"] and "event3" in sensor._open_devices)
        # opening the FIFO for writing only works once the sensor opened it for reading
        writer = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(writer, event(EV_SYN))
            await asyncio.sleep(0.1)
            assert manager.published == ["OFF"]

            os.write(writer, event(EV_KEY, 30, 1) + event(EV_SYN))
            await wait_for(lambda: manager.published == ["OFF", "ON"])
            # more input keeps it on, without publishing it again
            for _ in range(3):
                await asyncio.sleep(0.1)
                os.write(writer, event(EV_REL, 0, 1))
            assert manager.published == ["OFF", "ON"]

            await wait_for(lambda: manager.published == ["OFF", "ON", "OFF"])
        finally:
            os.close(writer)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert sensor._open_devices == {}

    asyncio.run(run())


def test_device_that_cannot_be_opened_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(input_component, "DEVICE_SCAN_INTERVAL", 0.01)
    sensor, manager, fifo = make_sensor(tmp_path, idle_timeout=0.2)
    fifo.unlink()

    async def run():
        task = asyncio.create_task(sensor.start_polling())
        await wait_for(lambda: "event3" in sensor._failed_devices)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    assert sensor._open_devices == {}
