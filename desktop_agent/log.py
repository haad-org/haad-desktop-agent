import logging
import re
import click
import sys

class DesktopAgentFormatter(logging.Formatter):
    HIGHLIGHT_RE = re.compile(
        r'(?P<action>\b(?i:starting|connected|registered|publishing|failed|updating|setting|executing|command|fallback)\b)|'
        r'(?P<entity>\b[a-zA-Z_][a-zA-Z0-9_]*\.[a-zA-Z0-9_]+\b)|'
        r'(?P<bool>\b(?:True|False|ON|OFF|on|off|unavailable|unknown)\b)|'
        r'(?P<number>\b\d+(?:\.\d+)?\b)|'
        r'(?P<string>[\'"][^\'"]+[\'"])'
    )

    LEVEL_COLORS = {
        logging.DEBUG: "cyan",
        logging.INFO: "green",
        logging.WARNING: "yellow",
        logging.ERROR: "red",
        logging.CRITICAL: "magenta",
    }

    ACTION_COLORS = {
        "starting": "cyan",
        "connected": "green",
        "registered": "magenta",
        "publishing": "blue",
        "failed": "red",
        "updating": "cyan",
        "setting": "blue",
        "executing": "yellow",
        "command": "yellow",
        "fallback": "yellow"
    }

    def formatTime(self, record, datefmt=None):
        base_time = super().formatTime(record, datefmt)
        return f"{base_time}.{int(record.msecs):03d}"

    def format(self, record):
        level_color = self.LEVEL_COLORS.get(record.levelno, "white")
        levelname = click.style(f"[{record.levelname}]", fg=level_color, bold=True)
        name = click.style(record.name, fg="blue")

        msg = str(record.getMessage())

        def _highlight(match):
            if match.group('action'):
                action_word = match.group('action')
                color = self.ACTION_COLORS.get(action_word.lower(), "blue")
                return click.style(action_word, fg=color, bold=True)
            elif match.group('entity'):
                return click.style(match.group('entity'), fg='magenta')
            elif match.group('bool'):
                return click.style(match.group('bool'), fg='yellow')
            elif match.group('number'):
                return click.style(match.group('number'), fg='cyan')
            elif match.group('string'):
                return click.style(match.group('string'), fg='green', dim=True)
            return match.group(0)

        msg = self.HIGHLIGHT_RE.sub(_highlight, msg)
        
        timestamp = click.style(self.formatTime(record, "%H:%M:%S"), fg="white", dim=True)
        return f"{timestamp} {levelname} {name}: {msg}"

def setup_logging(level=logging.INFO):
    logger = logging.getLogger()
    logger.setLevel(level)
    
    # Remove existing handlers
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(DesktopAgentFormatter())
    logger.addHandler(console_handler)
