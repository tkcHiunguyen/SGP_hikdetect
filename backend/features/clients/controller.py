"""HTTP controllers for client device registration and inspection."""

from __future__ import annotations

from fastapi import HTTPException, Request, Response

from .schemas import ClientDeviceResponse, ClientRegisterRequest
from .service import client_service, extract_peer_ip


def _request_ip(request: Request) -> str | None:
    peer = request.client.host if request.client and request.client.host else None
    return extract_peer_ip(peer, request.headers.get("x-forwarded-for"))


async def list_client_devices(response: Response) -> list[ClientDeviceResponse]:
    """Return all known client devices ordered by online status and recent activity."""
    response.headers["Cache-Control"] = "no-store"
    return await client_service.list_clients()


async def register_client_device(
    payload: ClientRegisterRequest,
    request: Request,
    response: Response,
) -> ClientDeviceResponse:
    """Register or update a client device record in MySQL."""
    response.headers["Cache-Control"] = "no-store"
    record = await client_service.register_client(
        payload,
        last_ip=_request_ip(request),
        user_agent=request.headers.get("user-agent"),
        is_active=None,
    )
    if record is None:
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    return record
