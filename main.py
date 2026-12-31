from fastapi import FastAPI
from socketio import ASGIApp

from backend import config
from backend.exceptions import register_exception_handlers
from backend.features.cameras.events import camera_events, register_camera_socket_handlers
from backend.features.cameras.service import camera_service
from backend.features.clients.events import register_client_socket_handlers
from backend.features.clients.service import client_service
from backend.features.detection.events import detection_events, register_detection_socket_handlers
from backend.features.detection.service import detection_service
from backend.lifespan import app_lifespan
from backend.router import router
from backend.socket import socket_server

app = FastAPI(title="HIK Detect API", lifespan=app_lifespan)
register_exception_handlers(app)
app.include_router(router)
register_camera_socket_handlers(camera_service, camera_events)
register_client_socket_handlers(client_service)
register_detection_socket_handlers(detection_service, detection_events)
camera_service.set_roi_lock_check(detection_service.is_live_running)
app.mount("/socket.io", ASGIApp(socket_server, socketio_path="/"))


if __name__ == "__main__":
    import sys

    import uvicorn

    uvicorn.main(
        args=["main:app", *sys.argv[1:]],
        default_map={
            "host": config.HOST,
            "port": config.PORT,
            "reload": config.DEBUG,
            "reload_dirs": ["backend"] if config.DEBUG else [],
            "log_level": "warning",
            "access_log": False,
            "ws_per_message_deflate": False,  # Raw camera frames travel over loopback.
        },
    )
