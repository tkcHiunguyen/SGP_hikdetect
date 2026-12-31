"""Socket.IO connect and disconnect hooks for tracking active client devices."""

from __future__ import annotations

from ...socket import register_connect_hook, register_disconnect_hook
from .service import ClientDeviceService, client_service


def register_client_socket_handlers(service: ClientDeviceService = client_service) -> None:
    async def on_connect(sid, environ, auth=None):
        await service.handle_socket_connect(sid, environ, auth)

    async def on_disconnect(sid):
        await service.handle_socket_disconnect(sid)

    register_connect_hook("clients", on_connect)
    register_disconnect_hook("clients", on_disconnect)
