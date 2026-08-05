from typing import Optional, Tuple, TYPE_CHECKING
from haad_mqtt_autodiscovery import MQTTDevice
from desktop_agent.core import get_active_agent

if TYPE_CHECKING:
    from haad_mqtt_autodiscovery.entity import MQTTEntity

class ComponentMixin:
    """
    Base mixin for all desktop agent components.
    Automatically registers the component with the active DesktopAgent context.
    """
    def _resolve_context(
        self, 
        namespace: str | None = None,
        device: MQTTDevice | None = None,
    ) -> Tuple[str, Optional[MQTTDevice]]:
        agent = get_active_agent()
        if agent:
            if not device:
                device = agent.device
            if not namespace:
                namespace = agent.namespace
        return namespace or "", device

    def _register_with_agent(self) -> None:
        agent = get_active_agent()
        if agent:
            agent.add(self)  # type: ignore[arg-type]
