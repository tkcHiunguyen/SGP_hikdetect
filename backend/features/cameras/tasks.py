import asyncio
import logging

from .service import camera_service

logger = logging.getLogger("uvicorn.hik")
SCAN_INTERVAL_SECONDS = 30
CONNECTION_CHECK_INTERVAL_SECONDS = 1


async def monitor_connection(stop: asyncio.Event) -> None:
    """Check only the active handle. Discovery keeps its own 30-second schedule."""
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=CONNECTION_CHECK_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            try:
                await camera_service.refresh_connection_status()
            except Exception as exc:
                logger.warning("Camera connection check failed (%s).", exc)


async def auto_scan_devices(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    logger.info("Camera auto-scan enabled (every %s s).", SCAN_INTERVAL_SECONDS)
    while not stop.is_set():
        next_scan_seconds = loop.time() + SCAN_INTERVAL_SECONDS
        try:
            await camera_service.scan_devices()
        except Exception as exc:
            logger.warning("Camera auto-scan failed (%s). Retrying next cycle.", exc)

        try:
            await asyncio.wait_for(stop.wait(), timeout=next_scan_seconds - loop.time())
        except asyncio.TimeoutError:
            continue
