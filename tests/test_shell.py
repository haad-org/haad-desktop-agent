import asyncio
import logging
import sys

from desktop_agent.components import shell
from desktop_agent.components.shell import ShellStateMixin, number_argument


class FakeEntity(ShellStateMixin):
    """The state handling of the shell components, without MQTT."""

    logger = logging.getLogger("test")

    def __init__(self, command_state, watch):
        self.command_state = command_state
        self.watch = watch
        self.poll_interval = 0.05
        self.applied = []

    async def _apply_state(self, text):
        self.applied.append(text)


def test_update_applies_the_output():
    entity = FakeEntity([sys.executable, "-c", "print(' 42 ')"], watch=False)
    asyncio.run(entity.update())
    assert entity.applied == ["42"]


def test_failed_command_changes_nothing():
    entity = FakeEntity([sys.executable, "-c", "import sys; sys.exit(1)"], watch=False)
    asyncio.run(entity.update())
    assert entity.applied == []


def test_watch_applies_every_line_of_the_stream():
    # the fake appends --watch, which python would take as its own option: use a script
    script = "import sys\nassert sys.argv[1:] == ['--watch']\nprint('a')\nprint('b', flush=True)"
    entity = FakeEntity([sys.executable, "-c", script], watch=True)

    async def run():
        task = asyncio.create_task(entity.start_polling())
        for _ in range(100):
            if len(entity.applied) >= 2:
                break
            await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(run())
    assert entity.applied[:2] == ["a", "b"]


def test_watch_restarts_a_stream_that_ended(monkeypatch):
    monkeypatch.setattr(shell, "STREAM_RESTART_DELAY", 0.05)
    entity = FakeEntity([sys.executable, "-c", "print('x', flush=True)"], watch=True)

    async def run():
        task = asyncio.create_task(entity.start_polling())
        for _ in range(100):
            if len(entity.applied) >= 4:
                break
            await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(run())
    # every restart is a stream line and a poll in between, so the value never goes stale
    assert len(entity.applied) >= 4
    assert set(entity.applied) == {"x"}


def test_restart_delay_is_spread(monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) >= 20:
            raise asyncio.CancelledError

    monkeypatch.setattr(shell.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(shell, "STREAM_RESTART_DELAY", 1.0)
    monkeypatch.setattr(shell, "STREAM_MAX_RESTART_DELAY", 1.0)
    entity = FakeEntity([sys.executable, "-c", "pass"], watch=True)

    try:
        asyncio.run(entity.start_polling())
    except asyncio.CancelledError:
        pass

    assert all(1.0 <= s <= 1.5 for s in sleeps), sleeps
    assert len(set(sleeps)) > 1, "no jitter"


def test_a_whole_number_is_an_integer_argument():
    # Home Assistant sends e.g. "43" or "43.0": `sysctrl audio volume set` rejects "43.0"
    assert number_argument(float("43")) == "43"
    assert number_argument(float("43.0")) == "43"
    assert number_argument(42.5) == "42.5"
    assert number_argument(-3.0) == "-3"
