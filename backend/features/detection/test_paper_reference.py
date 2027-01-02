"""Unit and API tests for Acquisition One paper snapshots and clean paper reference persistence."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

import cv2
import numpy as np

from backend.features.cameras.errors import CameraConflictError
from backend.features.cameras.repository import build_camera_key
from backend.features.cameras.schemas import CameraConnectionStatus, CameraSummary
from backend.features.cameras.service import CameraService
from backend.features.cameras.stream_runtime import Frame, StreamRuntime
from backend.features.detection import controller as detection_controller
from backend.features.detection.errors import DetectionParameterError
from backend.features.detection.events import DETECTION_PAPER_REFERENCE_EVENT, DetectionEventPublisher
from backend.features.detection.paper_reference import (
    PaperSnapshotStore,
    build_paper_reference_artifacts,
    delete_paper_reference_artifacts,
    encode_frame_png,
    resolve_artifact_path,
)
from backend.features.detection.repository import DetectionRepository
from backend.features.detection.schemas import RoiRect
from backend.features.detection.service import DetectionService
from main import app

CONN_ID = "a" * 32
STALE_CONN_ID = "b" * 32
CLIENT_UID = "550e8400-e29b-41d4-a716-446655440000"


def make_camera() -> CameraSummary:
    return CameraSummary(
        device_id="GigE:mac:02:AB:CD:EF:00:01",
        model="MV-CS020-10GM",
        serial="PYSIM0001",
        ip="192.168.1.10",
        transport="GigE",
        device_user=None,
        mac_address="02:AB:CD:EF:00:01",
        subnet_mask="255.255.255.0",
        gateway="192.168.1.1",
        manufacturer="Hikrobot",
        version="1.0",
        occupy_user=None,
    )


def make_mono_frame(width: int = 800, height: int = 600, value: int = 192, frame_index: int = 10) -> Frame:
    img = np.full((height, width), value, dtype=np.uint8)
    # Introduce deterministic +/- 2 variation so MAD is non-zero.
    img[:, ::2] = min(255, value + 2)
    return Frame(
        frame_index=frame_index,
        captured_at_unix_ms=1_735_440_000_000 + frame_index * 33,
        width=width,
        height=height,
        pixel_format="mono8",
        pixels=img.tobytes(),
        fps=30.0,
    )


class FakeSocketServer:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict, str | None]] = []

    async def emit(self, event: str, data: dict, to: str | None = None) -> None:
        self.events.append((event, data, to))


class FakeDetectionRepository(DetectionRepository):
    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self.records: dict[str, tuple[dict, int, str | None]] = {}
        self.versions: dict[str, int] = {}

    def is_available(self) -> bool:
        return self.available

    async def get_paper_reference(self, camera_key: str) -> tuple[dict, int] | None:
        if not self.available:
            return None
        row = self.records.get(camera_key)
        if row is None:
            return None
        return dict(row[0]), row[1]

    async def save_paper_reference(
        self,
        device: CameraSummary,
        reference: dict | None,
        *,
        client_uid: str | None = None,
    ) -> tuple[bool, int]:
        if not self.available:
            return False, 0
        key = build_camera_key(device)
        assert key is not None
        next_version = self.versions.get(key, 0) + 1
        self.versions[key] = next_version
        if reference is None:
            self.records.pop(key, None)
        else:
            self.records[key] = (dict(reference), next_version, client_uid)
        return True, next_version


class FakeCameraService(CameraService):
    def __init__(self, camera: CameraSummary) -> None:
        super().__init__()
        self.camera = camera
        self.connected = True
        self.connection_id = CONN_ID
        self.next_frame = make_mono_frame(frame_index=42)
        self.fresh_calls: list[bool] = []

    async def confirmed_camera_summary(self, device_id: str, connection_id: str) -> CameraSummary:
        if not self.connected or device_id != self.camera.device_id or connection_id != self.connection_id:
            raise CameraConflictError("The confirmed camera connection is no longer active.")
        return self.camera

    async def acquire_single_frame(
        self,
        device_id: str,
        connection_id: str,
        *,
        fresh: bool = False,
    ) -> tuple[CameraSummary, Frame]:
        summary = await self.confirmed_camera_summary(device_id, connection_id)
        self.fresh_calls.append(fresh)
        return summary, self.next_frame


async def asgi_request(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    query: str = "",
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int, dict[bytes, bytes], bytes]:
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
    raw_body = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    resp_headers = {k.lower(): v for k, v in start.get("headers", [])}
    return start["status"], resp_headers, raw_body


class PaperReferenceArtifactTests(unittest.TestCase):
    def test_build_artifacts_computes_median_mad_and_bounds_thumbnails(self) -> None:
        frame = make_mono_frame(width=1600, height=1200, value=190, frame_index=7)
        with tempfile.TemporaryDirectory() as tmp:
            base_dir = Path(tmp)
            meta = build_paper_reference_artifacts(
                frame,
                RoiRect(x=100, y=80, width=400, height=300),
                "GigE:PYSIM0001",
                base_dir=base_dir,
            )
            self.assertEqual(meta["source_width"], 1600)
            self.assertEqual(meta["source_height"], 1200)
            self.assertEqual(meta["frame_index"], 7)
            self.assertEqual(meta["level"], 191.0)
            self.assertAlmostEqual(meta["sigma"], 1.48, places=2)

            preview_path = resolve_artifact_path(meta["preview_path"], base_dir=base_dir)
            context_path = resolve_artifact_path(meta["context_path"], base_dir=base_dir)
            self.assertIsNotNone(preview_path)
            self.assertIsNotNone(context_path)
            preview_img = cv2.imread(str(preview_path), cv2.IMREAD_GRAYSCALE)
            context_img = cv2.imread(str(context_path), cv2.IMREAD_GRAYSCALE)
            self.assertLessEqual(max(preview_img.shape), 192)
            self.assertLessEqual(max(context_img.shape), 640)

            # Path traversal outside storage root is rejected.
            self.assertIsNone(resolve_artifact_path("../outside.png", base_dir=base_dir))

            delete_paper_reference_artifacts("GigE:PYSIM0001", base_dir=base_dir)
            self.assertIsNone(resolve_artifact_path(meta["context_path"], base_dir=base_dir))

    def test_build_artifacts_rejects_out_of_bounds_and_dark_patch(self) -> None:
        frame = make_mono_frame(width=100, height=80, value=180)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DetectionParameterError):
                build_paper_reference_artifacts(frame, RoiRect(x=60, y=10, width=50, height=20), "k", base_dir=Path(tmp))

        dark_frame = Frame(
            frame_index=1,
            captured_at_unix_ms=1000,
            width=64,
            height=64,
            pixel_format="mono8",
            pixels=bytes(64 * 64),
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DetectionParameterError):
                build_paper_reference_artifacts(
                    dark_frame,
                    RoiRect(x=4, y=4, width=20, height=20),
                    "k",
                    base_dir=Path(tmp),
                )

    def test_rgb8_color_frame_computes_grayscale_stats_and_encodes_png(self) -> None:
        rgb = np.full((120, 160, 3), (200, 200, 200), dtype=np.uint8)
        frame = Frame(
            frame_index=3,
            captured_at_unix_ms=2000,
            width=160,
            height=120,
            pixel_format="rgb8",
            pixels=rgb.tobytes(),
        )
        png = encode_frame_png(frame)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        with tempfile.TemporaryDirectory() as tmp:
            meta = build_paper_reference_artifacts(
                frame,
                RoiRect(x=10, y=10, width=40, height=40),
                "USB3:COLOR01",
                base_dir=Path(tmp),
            )
            self.assertEqual(meta["level"], 200.0)
            self.assertEqual(meta["sigma"], 0.0)

    def test_snapshot_store_evicts_oldest_entries(self) -> None:
        store = PaperSnapshotStore(max_entries=2, ttl_seconds=60.0)
        camera = make_camera()
        frame = make_mono_frame(width=32, height=32)
        png = encode_frame_png(frame)
        s1 = store.store(device_id=camera.device_id, connection_id=CONN_ID, camera_summary=camera, frame=frame, png_bytes=png)
        s2 = store.store(device_id=camera.device_id, connection_id=CONN_ID, camera_summary=camera, frame=frame, png_bytes=png)
        s3 = store.store(device_id=camera.device_id, connection_id=CONN_ID, camera_summary=camera, frame=frame, png_bytes=png)
        self.assertIsNone(store.get(s1.snapshot_id))
        self.assertIsNotNone(store.get(s2.snapshot_id))
        self.assertIsNotNone(store.get(s3.snapshot_id))


class CameraAcquireSingleFrameTests(unittest.IsolatedAsyncioTestCase):
    async def test_acquire_single_frame_reuses_stream_or_falls_back_to_mvs_grab(self) -> None:
        camera = make_camera()
        service = CameraService()
        service._connected_summary = camera
        service._connected_connection_id = CONN_ID

        # 1. Idle connected camera -> falls back to mvs.grab_single_frame.
        grabbed = make_mono_frame(width=64, height=48, frame_index=5)
        with (
            patch("backend.features.cameras.service.mvs.connection_status", return_value=CameraConnectionStatus(
                connected=True, streaming=False, device_id=camera.device_id, connection_id=CONN_ID,
            )),
            patch("backend.features.cameras.service.mvs.current_stream", return_value=None),
            patch("backend.features.cameras.service.mvs.grab_single_frame", return_value=grabbed) as grab_mock,
        ):
            summary, frame = await service.acquire_single_frame(camera.device_id, CONN_ID, fresh=False)
            self.assertEqual(summary.serial, "PYSIM0001")
            self.assertEqual(frame.frame_index, 5)
            grab_mock.assert_called_once_with(camera.device_id, CONN_ID)

        # 2. Streaming camera -> reuses StreamRuntime latest_frame, and waits for newer frame on fresh=True.
        counter = {"n": 0}
        gate = threading.Event()

        def reader(ready: threading.Event) -> Frame | None:
            if counter["n"] >= 1 and not gate.wait(timeout=0.05):
                return None
            counter["n"] += 1
            return make_mono_frame(width=64, height=48, frame_index=counter["n"])

        runtime = StreamRuntime(camera.device_id, reader)
        runtime.start()
        try:
            deadline = time.monotonic() + 1.0
            while runtime.latest_frame() is None and time.monotonic() < deadline:
                await asyncio.sleep(0.01)

            with (
                patch("backend.features.cameras.service.mvs.connection_status", return_value=CameraConnectionStatus(
                    connected=True, streaming=True, device_id=camera.device_id, connection_id=CONN_ID,
                )),
                patch("backend.features.cameras.service.mvs.current_stream", return_value=runtime),
                patch("backend.features.cameras.service.mvs.grab_single_frame") as grab_mock,
            ):
                _, frame_initial = await service.acquire_single_frame(camera.device_id, CONN_ID, fresh=False)
                self.assertEqual(frame_initial.frame_index, 1)
                grab_mock.assert_not_called()

                async def release_next() -> None:
                    await asyncio.sleep(0.02)
                    gate.set()

                release_task = asyncio.create_task(release_next())
                _, frame_retake = await service.acquire_single_frame(camera.device_id, CONN_ID, fresh=True)
                await release_task
                self.assertGreater(frame_retake.frame_index, frame_initial.frame_index)
                grab_mock.assert_not_called()
        finally:
            gate.set()
            runtime.stop()


class PaperReferenceApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_snapshot_apply_get_image_and_clear_end_to_end(self) -> None:
        camera = make_camera()
        fake_cam = FakeCameraService(camera)
        fake_repo = FakeDetectionRepository()
        fake_socket = FakeSocketServer()
        publisher = DetectionEventPublisher(fake_socket)

        with tempfile.TemporaryDirectory() as tmp:
            service = DetectionService(
                cameras=fake_cam,
                events=publisher,
                repository=fake_repo,
                artifacts_dir=Path(tmp),
            )
            with patch.object(detection_controller, "detection_service", service):
                # 1. Capture initial snapshot.
                status, _, raw = await asgi_request(
                    "POST",
                    "/api/detection/paper-reference/snapshot",
                    {"device_id": camera.device_id, "connection_id": CONN_ID, "fresh": False},
                )
                self.assertEqual(status, 200)
                snap = json.loads(raw)
                self.assertEqual(snap["width"], 800)
                self.assertEqual(snap["height"], 600)
                self.assertEqual(snap["frame_index"], 42)
                self.assertEqual(fake_cam.fresh_calls, [False])

                # 2. Fetch temporary snapshot PNG.
                img_status, img_headers, img_bytes = await asgi_request("GET", snap["image_url"])
                self.assertEqual(img_status, 200)
                self.assertEqual(img_headers[b"content-type"], b"image/png")
                self.assertTrue(img_bytes.startswith(b"\x89PNG\r\n\x1a\n"))

                # 3. Apply ROI to compute and persist sample in MySQL + disk.
                apply_status, _, apply_raw = await asgi_request(
                    "POST",
                    "/api/detection/paper-reference",
                    {
                        "device_id": camera.device_id,
                        "connection_id": CONN_ID,
                        "snapshot_id": snap["snapshot_id"],
                        "crop": {"x": 100, "y": 80, "width": 200, "height": 150},
                    },
                    headers=[(b"x-client-id", CLIENT_UID.encode("ascii"))],
                )
                self.assertEqual(apply_status, 200)
                applied = json.loads(apply_raw)
                sample = applied["sample"]
                self.assertIsNotNone(sample)
                self.assertEqual(sample["level"], 193.0)
                self.assertAlmostEqual(sample["sigma"], 1.48, places=2)
                self.assertEqual(sample["version"], 1)
                self.assertEqual(fake_socket.events[-1][0], DETECTION_PAPER_REFERENCE_EVENT)

                # Consumed snapshot is evicted immediately from RAM after Apply succeeds.
                evicted_status, _, _ = await asgi_request("GET", snap["image_url"])
                self.assertEqual(evicted_status, 404)

                # 4. Read persisted sample back via GET and load stored context PNG.
                query = urlencode({"device_id": camera.device_id, "connection_id": CONN_ID})
                get_status, _, get_raw = await asgi_request("GET", "/api/detection/paper-reference", query=query)
                self.assertEqual(get_status, 200)
                self.assertEqual(json.loads(get_raw)["sample"]["level"], 193.0)

                ctx_path, _, ctx_query = sample["context_url"].partition("?")
                ctx_status, ctx_headers, ctx_bytes = await asgi_request("GET", ctx_path, query=ctx_query)
                self.assertEqual(ctx_status, 200)
                self.assertEqual(ctx_headers[b"content-type"], b"image/png")
                self.assertTrue(ctx_bytes.startswith(b"\x89PNG\r\n\x1a\n"))

                # 4b. If DB fails during a second Apply, v1 PNG artifacts remain untouched and no .staged files leak.
                fake_cam.next_frame = make_mono_frame(value=120, frame_index=43)
                snap2_status, _, snap2_raw = await asgi_request(
                    "POST",
                    "/api/detection/paper-reference/snapshot",
                    {"device_id": camera.device_id, "connection_id": CONN_ID, "fresh": True},
                )
                self.assertEqual(snap2_status, 200)
                snap2 = json.loads(snap2_raw)
                fake_repo.available = False
                fail_status, _, _ = await asgi_request(
                    "POST",
                    "/api/detection/paper-reference",
                    {
                        "device_id": camera.device_id,
                        "connection_id": CONN_ID,
                        "snapshot_id": snap2["snapshot_id"],
                        "crop": {"x": 20, "y": 20, "width": 100, "height": 100},
                    },
                )
                self.assertEqual(fail_status, 503)
                fake_repo.available = True
                _, _, ctx_bytes_after = await asgi_request("GET", ctx_path, query=ctx_query)
                self.assertEqual(ctx_bytes_after, ctx_bytes)
                self.assertEqual(list(Path(tmp).rglob("*.staged")), [])

                # 5. Live Detect running refuses snapshot / apply / clear with 409.
                with patch.object(service, "is_live_running", return_value=True):
                    blocked_status, _, _ = await asgi_request(
                        "POST",
                        "/api/detection/paper-reference/snapshot",
                        {"device_id": camera.device_id, "connection_id": CONN_ID, "fresh": True},
                    )
                    self.assertEqual(blocked_status, 409)

                # 6. Clear sample removes MySQL reference and disk files.
                del_status, _, del_raw = await asgi_request(
                    "DELETE",
                    "/api/detection/paper-reference",
                    query=query,
                    headers=[(b"x-client-id", CLIENT_UID.encode("ascii"))],
                )
                self.assertEqual(del_status, 200)
                self.assertIsNone(json.loads(del_raw)["sample"])
                missing_status, _, _ = await asgi_request("GET", ctx_path, query=ctx_query)
                self.assertEqual(missing_status, 404)

                # 7. Disconnected camera refuses snapshot with 409.
                fake_cam.connected = False
                disc_status, _, _ = await asgi_request(
                    "POST",
                    "/api/detection/paper-reference/snapshot",
                    {"device_id": camera.device_id, "connection_id": CONN_ID, "fresh": False},
                )
                self.assertEqual(disc_status, 409)


if __name__ == "__main__":
    unittest.main()
