import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import config
from .db.connection import close_db, init_db, ping_db
from .features.cameras.service import camera_service
from .features.cameras.tasks import auto_scan_devices, monitor_connection
from .features.clients.service import client_service
from .features.detection.service import detection_service
from .router import FEATURE_ROUTERS, api
from .socket import socket_server

logger = logging.getLogger("uvicorn.hik")


@asynccontextmanager
async def app_lifespan(_app: FastAPI):
    engine = init_db()
    if engine is not None:
        ok, err = await ping_db()
        if ok:
            logger.info("MySQL connected (%s:%s/%s).", config.DB_HOST, config.DB_PORT, config.DB_NAME)
            await client_service.startup()
        else:
            logger.warning("MySQL unavailable (%s:%s/%s): %s", config.DB_HOST, config.DB_PORT, config.DB_NAME, err)
    else:
        logger.info("MySQL not configured (set DB_USER and DB_NAME in .env to enable).")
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
                try:
                    detection_service.shutdown()
                    camera_service.shutdown()
                    await client_service.shutdown()
                finally:
                    await close_db()
                    logger.info("HIK Detect API stopped.")
