"""FastAPI HTTP routes for tracked client devices."""

from fastapi import APIRouter

from .controller import list_client_devices, register_client_device

clients_router = APIRouter(prefix="/clients", tags=["clients"])
clients_router.get(
    "",
    operation_id="list_client_devices",
    summary="List known web and desktop client devices",
)(list_client_devices)
clients_router.post(
    "/register",
    operation_id="register_client_device",
    summary="Register or refresh a client device record",
    responses={503: {"description": "MySQL database unavailable"}},
)(register_client_device)
