from fastapi import APIRouter

from .features.cameras.router import camera_router, camera_stream_router
from .features.clients.router import clients_router
from .features.detection.router import detection_router, detection_stream_router
from .features.history.router import router as history_router
from .health import health

FEATURE_ROUTERS = (camera_router, clients_router, detection_router, history_router)

router = APIRouter()
router.include_router(camera_stream_router)
router.include_router(detection_stream_router)
api = APIRouter(prefix="/api")
for feature_router in FEATURE_ROUTERS:
    api.include_router(feature_router)


api.get("/health", operation_id="health")(health)
router.include_router(api)
