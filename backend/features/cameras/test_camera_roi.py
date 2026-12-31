"""Unit and API tests for camera_devices upsert, MySQL ROI persistence and Live Detect ROI lock."""

from __future__ import annotations

import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.features.cameras import controller as camera_controller
from backend.features.cameras.events import CameraEventPublisher
from backend.features.cameras.repository import CameraRepository, build_camera_key
from backend.features.cameras.schemas import (
    CameraConnectionStatus,
    CameraRoiRect,
    CameraSummary,
    ConnectDeviceRequest,
)
from backend.features.cameras.service import CameraService
from main import app

CONN_ID = "a" * 32
STALE_CONN_ID = "b" * 32
CLIENT_UID = "550e8400-e29b-41d4-a716-446655440000"


def make_camera(ip: str = "192.168.1.10") -> CameraSummary:
    return CameraSummary(
        device_id="GigE:mac:02:AB:CD:EF:00:01",
        model="MV-CS020-10GM",
        serial="PYSIM0001",
        ip=ip,
        transport="GigE",
        device_user=None,
        mac_address="02:AB:CD:EF:00:01",
        subnet_mask="255.255.255.0",
        gateway="192.168.1.1",
        manufacturer="Hikrobot",
        version="1.0",
        occupy_user=None,
    )


class FakeSocketServer:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict, str | None]] = []

    async def emit(self, event: str, data: dict, to: str | None = None) -> None:
        self.events.append((event, data, to))


class FakeCameraRepository(CameraRepository):
    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self.cameras: dict[str, CameraSummary] = {}
        self.rois: dict[str, tuple[bool, CameraRoiRect, int, int, str | None]] = {}

    def is_available(self) -> bool:
        return self.available

    async def upsert_cameras(self, devices: list[CameraSummary]) -> None:
        if not self.available:
            return
        for dev in devices:
            self.cameras[build_camera_key(dev)] = dev

    async def upsert_camera(self, device: CameraSummary) -> int | None:
        if not self.available:
            return None
        key = build_camera_key(device)
        self.cameras[key] = device
        return 1

    async def get_roi(self, camera_key: str) -> tuple[bool, CameraRoiRect, int, int] | None:
        if not self.available:
            return None
        row = self.rois.get(camera_key)
        if row is None:
            return None
        enabled, rect, fw, fh, _uid = row
        return enabled, rect, fw, fh

    async def save_roi(
        self,
        device: CameraSummary,
        *,
        enabled: bool,
        rect: CameraRoiRect,
        frame_width: int,
        frame_height: int,
        client_uid: str | None = None,
    ) -> bool:
        if not self.available:
            return False
        key = build_camera_key(device)
        self.cameras[key] = device
        self.rois[key] = (enabled, rect, frame_width, frame_height, client_uid)
        return True


async def asgi_request(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    query: str = "",
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int, dict]:
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    req_headers = [(b"content-type", b"application/json"), *(headers or [])]
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query.encode("utf-8"),
        "headers": req_headers,
    }
    receive = AsyncMock(return_value={"type": "http.request", "body": body, "more_body": False})
    events: list[dict] = []

    async def send(event: dict) -> None:
        events.append(event)

    await app(scope, receive, send)
    start = next(e for e in events if e["type"] == "http.response.start")
    raw = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    return start["status"], json.loads(raw)


class CameraRoiPersistenceTests(unittest.IsolatedAsyncioTestCase):
    def test_camera_key_stays_stable_across_ip_changes(self) -> None:
        cam_a = make_camera(ip="192.168.1.10")
        cam_b = make_camera(ip="192.168.1.99")
        self.assertEqual(build_camera_key(cam_a), "GigE:PYSIM0001")
        self.assertEqual(build_camera_key(cam_a), build_camera_key(cam_b))

        anonymous = CameraSummary(
            device_id=None,
            model="Unknown",
            serial="",
            ip=None,
            transport="GigE",
            device_user=None,
            mac_address=None,
            subnet_mask=None,
            gateway=None,
            manufacturer=None,
            version=None,
            occupy_user=None,
        )
        self.assertIsNone(build_camera_key(anonymous))

    async def test_scan_and_connect_persist_camera_and_roi_endpoints_enforce_lock(self) -> None:
        cam = make_camera()
        repo = FakeCameraRepository()
        sio = FakeSocketServer()
        detect_running = {"active": False}
        service = CameraService(
            CameraEventPublisher(sio),
            repository=repo,
            roi_lock_check=lambda: detect_running["active"],
        )
        connected_status = CameraConnectionStatus(
            connected=True,
            streaming=True,
            device_id=cam.device_id,
            connection_id=CONN_ID,
        )

        with (
            patch.object(camera_controller, "camera_service", service),
            patch("backend.features.cameras.service.mvs.enumerate_devices", return_value=[cam]),
            patch("backend.features.cameras.service.mvs.connect_device", return_value=connected_status),
            patch("backend.features.cameras.service.mvs.connection_status", return_value=connected_status),
            patch("backend.features.cameras.service.mvs.current_stream", return_value=None),
        ):
            # Scan persists discovered camera into camera_devices.
            found = await service.scan_devices()
            self.assertEqual(len(found), 1)
            self.assertIn("GigE:PYSIM0001", repo.cameras)

            # Connect succeeds and GET /api/camera/roi starts empty.
            await service.connect_device(ConnectDeviceRequest(**cam.__dict__))
            status, body = await asgi_request(
                "GET",
                "/api/camera/roi",
                query=f"device_id={cam.device_id}&connection_id={CONN_ID}",
            )
            self.assertEqual(status, 200)
            self.assertFalse(body["enabled"])
            self.assertIsNone(body["rect"])

            # POST /api/camera/roi saves to repository with x-client-id and broadcasts camera-roi.
            sio.events.clear()
            status, saved = await asgi_request(
                "POST",
                "/api/camera/roi",
                {
                    "device_id": cam.device_id,
                    "connection_id": CONN_ID,
                    "enabled": True,
                    "rect": {"x": 100, "y": 50, "width": 640, "height": 480},
                    "frame_width": 1600,
                    "frame_height": 1200,
                },
                headers=[(b"x-client-id", CLIENT_UID.encode("utf-8"))],
            )
            self.assertEqual(status, 200)
            self.assertTrue(saved["enabled"])
            self.assertEqual(saved["rect"], {"x": 100, "y": 50, "width": 640, "height": 480})
            self.assertEqual(repo.rois["GigE:PYSIM0001"][4], CLIENT_UID)
            self.assertTrue(any(ev == "camera-roi" and data["enabled"] is True for ev, data, _ in sio.events))

            # Out-of-bounds rect returns 422; stale session returns 409.
            status_oob, _ = await asgi_request(
                "POST",
                "/api/camera/roi",
                {
                    "device_id": cam.device_id,
                    "connection_id": CONN_ID,
                    "enabled": True,
                    "rect": {"x": 1400, "y": 0, "width": 400, "height": 200},
                    "frame_width": 1600,
                    "frame_height": 1200,
                },
            )
            self.assertEqual(status_oob, 422)

            status_stale, _ = await asgi_request(
                "POST",
                "/api/camera/roi",
                {
                    "device_id": cam.device_id,
                    "connection_id": STALE_CONN_ID,
                    "enabled": False,
                    "rect": {"x": 0, "y": 0, "width": 640, "height": 480},
                    "frame_width": 1600,
                    "frame_height": 1200,
                },
            )
            self.assertEqual(status_stale, 409)

            # While Live Detect is running, ROI updates are blocked with 409.
            detect_running["active"] = True
            status_locked, locked_body = await asgi_request(
                "POST",
                "/api/camera/roi",
                {
                    "device_id": cam.device_id,
                    "connection_id": CONN_ID,
                    "enabled": False,
                    "rect": {"x": 100, "y": 50, "width": 640, "height": 480},
                    "frame_width": 1600,
                    "frame_height": 1200,
                },
            )
            self.assertEqual(status_locked, 409)
            self.assertIn("Live Detect", locked_body["detail"])

            # When DB is unavailable, POST returns 503.
            detect_running["active"] = False
            repo.available = False
            status_db_down, _ = await asgi_request(
                "POST",
                "/api/camera/roi",
                {
                    "device_id": cam.device_id,
                    "connection_id": CONN_ID,
                    "enabled": False,
                    "rect": {"x": 100, "y": 50, "width": 640, "height": 480},
                    "frame_width": 1600,
                    "frame_height": 1200,
                },
            )
            self.assertEqual(status_db_down, 503)


if __name__ == "__main__":
    unittest.main()
