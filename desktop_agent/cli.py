import argparse
import sys
import os
import importlib.util

from desktop_agent.core import DesktopAgent

def main():
    parser = argparse.ArgumentParser(description="Run the desktop agent configuration")
    parser.add_argument("config", help="Path to the python config file (e.g. config.py)")
    args = parser.parse_args()

    config_path = os.path.abspath(args.config)
    if not os.path.exists(config_path):
        print(f"Error: Config file not found at {config_path}")
        sys.exit(1)

    # Load the python module dynamically
    spec = importlib.util.spec_from_file_location("desktop_agent_config", config_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["desktop_agent_config"] = module
    
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        print(f"Error loading config file: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    # Find the DesktopAgent instance in the module
    agent = None
    for name, obj in module.__dict__.items():
        if isinstance(obj, DesktopAgent):
            agent = obj
            break

    if not agent:
        print("Error: Could not find a DesktopAgent instance in the config file.")
        print("Did you forget to define 'with DesktopAgent(...) as agent:' ?")
        sys.exit(1)

    # Run the agent!
    agent.run()

if __name__ == "__main__":
    main()
