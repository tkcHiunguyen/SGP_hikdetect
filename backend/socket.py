"""Shared Socket.IO server for backend features."""

from collections.abc import Awaitable, Callable
import logging

from socketio import AsyncServer

logger = logging.getLogger("uvicorn.hik")
socket_server = AsyncServer(async_mode="asgi", always_connect=True)

_connect_hooks: dict[str, Callable[[str, dict, dict | None], Awaitable[None]]] = {}
_disconnect_hooks: dict[str, Callable[[str], Awaitable[None]]] = {}


def register_connect_hook(name: str, hook: Callable[[str, dict, dict | None], Awaitable[None]]) -> None:
    """Register an idempotent Socket.IO connect replay hook for a backend feature."""
    _connect_hooks[name] = hook


def register_disconnect_hook(name: str, hook: Callable[[str], Awaitable[None]]) -> None:
    """Register an idempotent Socket.IO disconnect hook for a backend feature."""
    _disconnect_hooks[name] = hook


@socket_server.event
async def connect(sid, environ, auth=None):
    for name, hook in tuple(_connect_hooks.items()):
        try:
            await hook(sid, environ, auth)
        except Exception as exc:
            logger.warning("Socket.IO connect hook '%s' failed (%s).", name, exc)


@socket_server.event
async def disconnect(sid):
    for name, hook in tuple(_disconnect_hooks.items()):
        try:
            await hook(sid)
        except Exception as exc:
            logger.warning("Socket.IO disconnect hook '%s' failed (%s).", name, exc)
