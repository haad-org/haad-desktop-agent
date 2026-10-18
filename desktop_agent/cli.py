import sys
import os
import importlib.util
import subprocess
from pathlib import Path

import click
import logging

from desktop_agent.core import DesktopAgent

SERVICE_NAME = "desktop-agent.service"


def render_service_unit(python: str, config_path: str) -> str:
    """
    A systemd user service running the agent while the user's graphical session is running, so the shell commands can
    reach the desktop: the session has to start graphical-session.target once it exported its environment (DISPLAY,
    ...) to the user manager. The .env file is read from the working directory, the directory of the config file.
    """
    return f"""[Unit]
Description=desktop-agent: bridges this PC into Home Assistant via MQTT
After=graphical-session.target
PartOf=graphical-session.target

[Service]
WorkingDirectory={os.path.dirname(config_path)}
ExecStart={python} -m desktop_agent.cli run -c {config_path}
Restart=always
RestartSec=5

[Install]
WantedBy=graphical-session.target
"""

@click.group()
def main():
    """Desktop Agent CLI"""
    pass

@main.command()
@click.option('-c', '--config', type=click.Path(exists=True, dir_okay=False), required=True, help="Path to configuration file")
@click.option('--log-level', type=click.Choice(['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'], case_sensitive=False), default='INFO', help="Set the logging level")
def run(config, log_level):
    """Run the desktop agent using the provided config file"""
    config_path = os.path.abspath(config)
    numeric_level = getattr(logging, log_level.upper())

    spec = importlib.util.spec_from_file_location("desktop_agent_config", config_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["desktop_agent_config"] = module
    
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        click.secho(f"Error loading config file: {e}", fg="red")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    agent = None
    for name, obj in module.__dict__.items():
        if isinstance(obj, DesktopAgent):
            agent = obj
            break

    if not agent:
        click.secho("Error: Could not find a DesktopAgent instance in the config file.", fg="red")
        click.echo("Did you forget to define 'with DesktopAgent(...) as agent:' ?")
        sys.exit(1)

    agent.run(log_level=numeric_level)


@main.command("install-service")
@click.option('-c', '--config', type=click.Path(exists=True, dir_okay=False), required=True, help="Path to configuration file")
def install_service(config):
    """Install and start a systemd user service running the agent with the given config file"""
    config_path = os.path.abspath(config)
    # the interpreter of this installation, e.g. the venv of "uv tool install", which stays the same on upgrades
    unit = render_service_unit(python=sys.executable, config_path=config_path)
    unit_path = Path.home() / ".config" / "systemd" / "user" / SERVICE_NAME
    unit_path.parent.mkdir(parents=True, exist_ok=True)
    unit_path.write_text(unit)
    click.echo(f"Wrote {unit_path}")

    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", SERVICE_NAME], check=True)
    # restart, not start: picks up a changed unit or config when it is already running
    subprocess.run(["systemctl", "--user", "restart", SERVICE_NAME], check=True)
    click.echo(f"Started {SERVICE_NAME}, see its logs with: journalctl --user -u {SERVICE_NAME} -f")


if __name__ == "__main__":
    main()
