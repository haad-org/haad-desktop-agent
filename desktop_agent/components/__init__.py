from desktop_agent.core import get_active_agent

class ComponentMixin:
    """
    Base mixin for all desktop agent components.
    Automatically registers the component with the active DesktopAgent context.
    """
    def __init__(self, *args, **kwargs):
        agent = get_active_agent()
        if agent:
            if "device" not in kwargs:
                kwargs["device"] = agent.device
            if "namespace" not in kwargs:
                kwargs["namespace"] = agent.namespace
            
        super().__init__(*args, **kwargs)
        
        if agent:
            agent.add(self)
