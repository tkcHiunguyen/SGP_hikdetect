import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .features.cameras.service import camera_service
from .features.cameras.tasks import auto_scan_devices, monitor_connection
from .features.detection.service import detection_service
from .router import FEATURE_ROUTERS, api
from .socket import socket_server

logger = logging.getLogger("uvicorn.hik")


@asynccontextmanager
async def app_lifespan(_app: FastAPI):
    camera_service.startup()
    detection_service.startup()
    for feature_router in FEATURE_ROUTERS:
        logger.info("Loaded router %s%s", api.prefix, feature_router.prefix)
    stop = asyncio.Event()
    scanner = asyncio.create_task(auto_scan_devices(stop))
    monitor = asyncio.create_task(monitor_connection(stop))
    logger.info("HIK Detect API ready.")
    try:
        yield
    finally:
        stop.set()
        try:
            await asyncio.gather(scanner, monitor)
        finally:
            try:
                await socket_server.shutdown()
            finally:
                detection_service.shutdown()
                camera_service.shutdown()
                logger.info("HIK Detect API stopped.")
