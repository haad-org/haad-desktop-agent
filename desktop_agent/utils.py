import socket
import logging

_LOGGER = logging.getLogger("desktop_agent.utils")

def get_local_ip() -> str:
    """
    Returns the local IP address of the machine by creating a dummy UDP connection.
    Defaults to 127.0.0.1 if unable to resolve.
    """
    local_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Doesn't actually have to connect, just needs to establish a route
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except OSError as e:
        _LOGGER.debug(f"Failed to resolve local IP, defaulting to {local_ip}: {e}")
    return local_ip
