import asyncio
import logging
from desktop_agent.components import ComponentMixin

class PollingMixin(ComponentMixin):
    """
    Mixin for entities that need to periodically poll a value.
    Automatically registers the entity with the active DesktopAgent.
    """
    
    poll_interval: float = 1.0
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.logger = logging.getLogger(f"{self.__class__.__name__}.{getattr(self, 'identifier', 'unknown')}")

    async def update(self):
        """Override this method to fetch and update the state."""
        pass

    async def start_polling(self):
        while True:
            try:
                await self.update()
            except Exception as e:
                self.logger.error(f"Error updating entity: {e}", exc_info=True)
            
            await asyncio.sleep(self.poll_interval)
