"""Shared Socket.IO server for backend features."""

from socketio import AsyncServer


socket_server = AsyncServer(async_mode="asgi", always_connect=True)
