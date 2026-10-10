import asyncio
import sys

import pytest

from desktop_agent.commands import parse_command, run_command, stream_lines, with_value


def test_parse_command_splits_like_a_shell_but_does_not_run_one():
    assert parse_command("sysctrl display redshift brightness -d 'DisplayPort-1'") == [
        "sysctrl", "display", "redshift", "brightness", "-d", "DisplayPort-1"]
    assert parse_command(["a", "b c"]) == ["a", "b c"]


@pytest.mark.parametrize("command", [
    "sysctrl audio volume muted | grep -q yes",
    "a && b",
    "a; b",
    "echo $(id)",
    "echo `id`",
    "a > file",
    "",
])
def test_parse_command_rejects_shell_syntax(command):
    with pytest.raises(ValueError):
        parse_command(command)


def test_value_can_not_inject_a_command():
    argv = with_value(parse_command("sysctrl audio volume set {value}"), "50; rm -rf ~")
    assert argv == ["sysctrl", "audio", "volume", "set", "50; rm -rf ~"]


def test_run_command_result():
    result = asyncio.run(run_command([sys.executable, "-c", "print('hi')"]))
    assert result.ok and result.text == "hi"

    result = asyncio.run(run_command([sys.executable, "-c", "import sys; sys.exit(3)"]))
    assert not result.ok and result.returncode == 3

    result = asyncio.run(run_command(["/nonexistent/tool"]))
    assert not result.ok and result.returncode == 127


def test_run_command_uses_stderr_as_text_when_stdout_is_empty():
    result = asyncio.run(run_command([sys.executable, "-c", "import sys; print('x', file=sys.stderr)"]))
    assert result.ok and result.text == "x"


def test_run_command_times_out_and_kills():
    result = asyncio.run(run_command([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.3))
    assert result.timed_out and not result.ok


def test_stream_lines():
    async def collect():
        async with stream_lines([sys.executable, "-c", "print('a'); print('b', flush=True)"]) as lines:
            return [line async for line in lines]

    assert asyncio.run(collect()) == ["a", "b"]


def test_stream_lines_kills_a_running_process_when_left():
    async def run():
        async with stream_lines([sys.executable, "-u", "-c", "import time\nprint('x')\ntime.sleep(60)"]) as lines:
            return await anext(lines)

    # returns at once, instead of waiting for the process
    assert asyncio.run(asyncio.wait_for(run(), 5)) == "x"
