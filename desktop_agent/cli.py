import sys
import os
import importlib.util
import click
import logging

from desktop_agent.core import DesktopAgent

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

if __name__ == "__main__":
    main()
