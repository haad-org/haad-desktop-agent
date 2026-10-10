"""Running external commands: no shell, a timeout, and long running streams."""
import asyncio
import contextlib
import shlex
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

DEFAULT_TIMEOUT = 10.0

# tokens that only mean something to a shell, a command using them was written for `sh -c`
_SHELL_TOKENS = {"|", "||", "&&", "&", ";", ">", ">>", "<", "<<", "(", ")", ";;"}


def _split(command: str) -> list[str]:
    # punctuation_chars makes shell operators separate tokens, even without spaces around them
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)


def parse_command(command: str | Sequence[str]) -> list[str]:
    """
    Splits a command into its arguments. The command is never run through a shell, so a value
    that ends up in an argument can not inject another command.
    """
    argv = _split(command) if isinstance(command, str) else list(command)
    if not argv:
        raise ValueError("empty command")
    for token in argv:
        if token in _SHELL_TOKENS or "$(" in token or "`" in token:
            raise ValueError(
                f"{command!r} uses shell syntax ({token!r}), commands are not run through a shell: "
                "use state_on/value_template instead of pipes"
            )
    return argv


def with_value(argv: Sequence[str], value: str) -> list[str]:
    """Substitutes {value} in the arguments of a command template."""
    return [token.replace("{value}", value) for token in argv]


@dataclass
class CommandResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    @property
    def text(self) -> str:
        """stdout, or stderr for tools that print their answer there."""
        return self.stdout.strip() or self.stderr.strip()


async def run_command(argv: Sequence[str], timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
    """Runs a command to completion. A command that takes longer than the timeout is killed."""
    try:
        process = await asyncio.create_subprocess_exec(
            *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except OSError as e:
        return CommandResult(returncode=127, stdout="", stderr=str(e))

    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        return CommandResult(returncode=-1, stdout="", stderr=f"timed out after {timeout}s", timed_out=True)

    return CommandResult(process.returncode, stdout.decode(errors="replace"), stderr.decode(errors="replace"))


@contextlib.asynccontextmanager
async def stream_lines(argv: Sequence[str]) -> AsyncIterator[AsyncIterator[str]]:
    """
    Runs a long lived command and yields its output line by line, until it ends. The process is
    killed when the context is left.
    """
    process = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )

    async def lines() -> AsyncIterator[str]:
        assert process.stdout is not None
        while True:
            line = await process.stdout.readline()
            if not line:
                return
            yield line.decode(errors="replace").rstrip("\n")

    try:
        yield lines()
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
        await process.wait()
