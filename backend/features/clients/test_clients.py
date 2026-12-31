"""Unit and API tests for client device registration and Socket.IO active tracking."""

from __future__ import annotations

from datetime import datetime, timezone
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.features.clients import controller as clients_controller
from backend.features.clients.repository import ClientDeviceRepository
from backend.features.clients.schemas import ClientDeviceResponse
from backend.features.clients.service import ClientDeviceService
from main import app

CLIENT_UID = "550e8400-e29b-41d4-a716-446655440000"


class FakeClientRepository(ClientDeviceRepository):
    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self.rows: dict[str, ClientDeviceResponse] = {}
        self.reset_calls = 0
        self._next_id = 1

    def is_available(self) -> bool:
        return self.available

    async def upsert(
        self,
        *,
        client_uid: str,
        client_type: str,
        label: str | None,
        overwrite_label: bool = False,
        os_name: str | None,
        browser_name: str | None,
        screen_resolution: str | None,
        device_pixel_ratio: float | None,
        timezone_name: str | None,
        user_agent: str | None,
        last_ip: str | None,
        is_active: bool,
    ) -> ClientDeviceResponse | None:
        if not self.available:
            return None
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        existing = self.rows.get(client_uid)
        if existing is None:
            record = ClientDeviceResponse(
                id=self._next_id,
                client_uid=client_uid,
                label=label,
                client_type=client_type,
                os_name=os_name,
                browser_name=browser_name,
                screen_resolution=screen_resolution,
                device_pixel_ratio=device_pixel_ratio,
                timezone=timezone_name,
                user_agent=user_agent,
                last_ip=last_ip,
                is_active=is_active,
                first_seen_at=now,
                last_seen_at=now,
            )
            self._next_id += 1
        else:
            record = existing.model_copy(
                update={
                    "label": label if (label and (overwrite_label or not existing.label)) else existing.label,
                    "client_type": client_type,
                    "os_name": os_name if os_name is not None else existing.os_name,
                    "browser_name": browser_name if browser_name is not None else existing.browser_name,
                    "screen_resolution": (
                        screen_resolution if screen_resolution is not None else existing.screen_resolution
                    ),
                    "device_pixel_ratio": (
                        device_pixel_ratio if device_pixel_ratio is not None else existing.device_pixel_ratio
                    ),
                    "timezone": timezone_name if timezone_name is not None else existing.timezone,
                    "user_agent": user_agent if user_agent is not None else existing.user_agent,
                    "last_ip": last_ip if last_ip is not None else existing.last_ip,
                    "is_active": is_active,
                    "last_seen_at": now,
                }
            )
        self.rows[client_uid] = record
        return record

    async def mark_inactive(self, client_uid: str) -> None:
        existing = self.rows.get(client_uid)
        if existing is not None:
            self.rows[client_uid] = existing.model_copy(update={"is_active": False})

    async def reset_all_inactive(self) -> None:
        self.reset_calls += 1
        for uid, row in list(self.rows.items()):
            self.rows[uid] = row.model_copy(update={"is_active": False})

    async def list_all(self) -> list[ClientDeviceResponse]:
        return list(self.rows.values())


async def asgi_request(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int, dict | list]:
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    req_headers = [(b"content-type", b"application/json"), *(headers or [])]
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": b"",
        "headers": req_headers,
        "client": ("192.168.1.50", 54321),
    }
    receive = AsyncMock(return_value={"type": "http.request", "body": body, "more_body": False})
    events: list[dict] = []

    async def send(event: dict) -> None:
        events.append(event)

    await app(scope, receive, send)
    start = next(e for e in events if e["type"] == "http.response.start")
    raw = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    return start["status"], json.loads(raw)


class ClientDeviceTests(unittest.IsolatedAsyncioTestCase):
    async def test_socket_multi_tab_tracking_and_metadata_fallback(self) -> None:
        repo = FakeClientRepository()
        service = ClientDeviceService(repo)
        await service.startup()
        self.assertEqual(repo.reset_calls, 1)

        environ = {
            "REMOTE_ADDR": "127.0.0.1",
            "HTTP_X_FORWARDED_FOR": "192.168.1.88, 127.0.0.1",
            "HTTP_USER_AGENT": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/132.0.0.0 Safari/537.36",
        }
        auth = {
            "client_uid": CLIENT_UID.upper(),
            "client_type": "web",
            "screen_resolution": "1920x1080",
            "device_pixel_ratio": 1.25,
            "timezone": "Asia/Ho_Chi_Minh",
        }

        # Two tabs share the same client_uid.
        first = await service.handle_socket_connect("sid-1", environ, auth)
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first.client_uid, CLIENT_UID)
        self.assertEqual(first.os_name, "Windows")
        self.assertEqual(first.browser_name, "Chrome")
        self.assertEqual(first.label, "Chrome · Windows")
        self.assertEqual(first.screen_resolution, "1920x1080")
        self.assertEqual(first.device_pixel_ratio, 1.25)
        self.assertEqual(first.timezone, "Asia/Ho_Chi_Minh")
        self.assertEqual(first.last_ip, "192.168.1.88")
        self.assertTrue(first.is_active)

        await service.handle_socket_connect("sid-2", environ, auth)
        await service.handle_socket_disconnect("sid-1")
        self.assertTrue(repo.rows[CLIENT_UID].is_active)

        # Closing the final tab marks the device inactive.
        await service.handle_socket_disconnect("sid-2")
        self.assertFalse(repo.rows[CLIENT_UID].is_active)

    async def test_rapid_reload_does_not_overwrite_active_with_stale_disconnect(self) -> None:
        gate = asyncio.Event()

        class SlowDisconnectRepo(FakeClientRepository):
            async def mark_inactive(self, client_uid: str) -> None:
                await gate.wait()
                await super().mark_inactive(client_uid)

        repo = SlowDisconnectRepo()
        service = ClientDeviceService(repo)
        environ = {"REMOTE_ADDR": "192.168.1.50", "HTTP_X_FORWARDED_FOR": "10.0.0.9"}
        auth = {"client_uid": CLIENT_UID, "client_type": "web"}

        rec = await service.handle_socket_connect("sid-old", environ, auth)
        assert rec is not None
        # Non-loopback peer ignores spoofed X-Forwarded-For.
        self.assertEqual(rec.last_ip, "192.168.1.50")

        disconnect_task = asyncio.create_task(service.handle_socket_disconnect("sid-old"))
        await asyncio.sleep(0)
        reconnect_task = asyncio.create_task(service.handle_socket_connect("sid-new", environ, auth))
        await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(disconnect_task, reconnect_task)
        self.assertTrue(repo.rows[CLIENT_UID].is_active)

    async def test_client_http_endpoints_validate_and_return_records(self) -> None:
        repo = FakeClientRepository()
        service = ClientDeviceService(repo)
        with patch.object(clients_controller, "client_service", service):
            status, body = await asgi_request(
                "POST",
                "/api/clients/register",
                {
                    "client_uid": CLIENT_UID,
                    "client_type": "desktop",
                    "label": "Line 1 Station",
                    "os_name": "Windows",
                    "screen_resolution": "2560x1440",
                    "device_pixel_ratio": 1.5,
                    "timezone": "Asia/Ho_Chi_Minh",
                },
                headers=[
                    (b"user-agent", b"EdgeWebView2/132.0"),
                    (b"x-forwarded-for", b"10.0.0.99"),
                ],
            )
            self.assertEqual(status, 200)
            assert isinstance(body, dict)
            self.assertEqual(body["label"], "Line 1 Station")
            self.assertEqual(body["browser_name"], "WebView2")
            self.assertEqual(body["last_ip"], "192.168.1.50")
            self.assertEqual(body["screen_resolution"], "2560x1440")
            self.assertFalse(body["is_active"])

            status_list, items = await asgi_request("GET", "/api/clients")
            self.assertEqual(status_list, 200)
            assert isinstance(items, list)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["client_uid"], CLIENT_UID)

            # Invalid resolution is rejected with 422.
            status_bad, _ = await asgi_request(
                "POST",
                "/api/clients/register",
                {"client_uid": CLIENT_UID, "screen_resolution": "invalid"},
            )
            self.assertEqual(status_bad, 422)

            # Unavailable DB returns 503 on register and empty list on GET.
            repo.available = False
            status_down, _ = await asgi_request(
                "POST",
                "/api/clients/register",
                {"client_uid": CLIENT_UID},
            )
            self.assertEqual(status_down, 503)


if __name__ == "__main__":
    unittest.main()
