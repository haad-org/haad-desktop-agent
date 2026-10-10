import asyncio
import random

from desktop_agent.components import ComponentMixin


class PollingMixin(ComponentMixin):
    """
    Mixin for entities that need to periodically poll a value.
    Automatically registers the entity with the active DesktopAgent.
    """

    poll_interval: float = 1.0

    async def update(self):
        """Override this method to fetch and update the state."""
        pass

    async def start_polling(self):
        # spread the entities over the interval instead of starting all commands at once
        await asyncio.sleep(random.uniform(0, self.poll_interval))
        await self._poll_forever()

    async def _poll_forever(self):
        while True:
            try:
                await self.update()
            except Exception as e:
                self.logger.error(f"Error updating entity: {e}", exc_info=True)

            await asyncio.sleep(self.poll_interval)
