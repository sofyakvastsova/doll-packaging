import asyncio
import signal

from app.db.database import initialize_database
from app.services.generation_worker import configured_concurrency, run_worker


async def main() -> None:
    initialize_database()
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signal_name, stop_event.set)
    await run_worker(concurrency=configured_concurrency(), stop_event=stop_event)


if __name__ == '__main__':
    asyncio.run(main())