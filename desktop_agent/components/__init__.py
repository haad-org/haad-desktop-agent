from desktop_agent.core import get_active_agent

class ComponentMixin:
    """
    Base mixin for all desktop agent components.
    Automatically registers the component with the active DesktopAgent context.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        agent = get_active_agent()
        if agent:
            agent.add(self)
