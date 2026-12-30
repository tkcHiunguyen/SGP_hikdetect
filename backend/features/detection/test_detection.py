"""Unit and integration tests for backend detection core, worker and REST API."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import unittest
from unittest.mock import AsyncMock, patch

import numpy as np

from backend.features.cameras.schemas import CameraConnectionStatus
from backend.features.cameras.service import CameraService
from backend.features.cameras.stream_runtime import Frame, StreamRuntime
from backend.features.detection import controller as detection_controller
from backend.features.detection.core.detection_engine import DetectEngine
from backend.features.detection.errors import DetectionConflictError
from backend.features.detection.events import DetectionEventPublisher
from backend.features.detection.schemas import RoiRect
from backend.features.detection.service import DetectionService
from main import app


def make_paper_image(width: int = 320, height: int = 240, level: int = 190) -> np.ndarray:
    return np.full((height, width), level, dtype=np.uint8)


def make_frame(image: np.ndarray, frame_index: int = 1) -> Frame:
    h, w = image.shape[:2]
    return Frame(
        frame_index=frame_index,
        captured_at_unix_ms=1_735_440_000_000 + frame_index * 33,
        width=w,
        height=h,
        pixel_format="mono8",
        pixels=image.tobytes(),
        fps=30.0,
    )


async def asgi_request(method: str, path: str, payload: dict | None = None) -> tuple[int, dict[bytes, bytes], bytes]:
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    receive = AsyncMock(return_value={"type": "http.request", "body": body, "more_body": False})
    events: list[dict] = []

    async def send(event: dict) -> None:
        events.append(event)

    await app(scope, receive, send)
    start = next(e for e in events if e["type"] == "http.response.start")
    raw_body = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    headers = {k.lower(): v for k, v in start.get("headers", [])}
    return start["status"], headers, raw_body


class FakeSocketServer:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict, str | None]] = []

    async def emit(self, event: str, data: dict, to: str | None = None) -> None:
        self.events.append((event, data, to))


CONN_ID = "a" * 32
STALE_CONN_ID = "b" * 32


class FakeCameraService(CameraService):
    def __init__(self) -> None:
        super().__init__()
        self.fake_status = CameraConnectionStatus(
            connected=True,
            streaming=True,
            device_id="cam-1",
            connection_id=CONN_ID,
        )
        self.fake_stream: StreamRuntime | None = None

    async def connection_status(self) -> CameraConnectionStatus:
        return self.fake_status

    async def current_stream(self) -> StreamRuntime | None:
        return self.fake_stream


class DetectionCoreTests(unittest.TestCase):
    def test_placeholder_pipeline_calls_paper_break_then_spot_detection(self) -> None:
        clean = make_paper_image()
        call_order: list[str] = []

        def fake_paper(img: np.ndarray) -> np.ndarray:
            call_order.append("paper_break")
            return img

        def fake_spot(img: np.ndarray) -> np.ndarray:
            call_order.append("spot_detection")
            return img

        engine = DetectEngine()
        with (
            patch("backend.features.detection.core.detection_engine.run_paper_break", side_effect=fake_paper),
            patch("backend.features.detection.core.detection_engine.run_spot_detection", side_effect=fake_spot),
        ):
            res = engine.process(clean, roi=(40, 30, 240, 180))
            self.assertEqual(call_order, ["paper_break", "spot_detection"])
            self.assertIs(res.image, clean)
            self.assertGreaterEqual(res.elapsed_ms, 0.0)

    def test_stream_runtime_supports_multiple_concurrent_sinks(self) -> None:
        received_a: list[int] = []
        received_b: list[int] = []
        gate = threading.Event()
        frame_counter = {"n": 0}
        img = make_paper_image(64, 64)

        def read_fn(_first_done: threading.Event) -> Frame | None:
            if frame_counter["n"] >= 5:
                time.sleep(0.01)
                return None
            frame_counter["n"] += 1
            if frame_counter["n"] >= 3:
                gate.set()
            return make_frame(img, frame_counter["n"])

        stream = StreamRuntime("cam-1", read_fn)
        stream.add_frame_sink("recording", lambda f: received_a.append(f.frame_index))
        stream.add_frame_sink("detection", lambda f: received_b.append(f.frame_index))
        stream.start()
        try:
            self.assertTrue(gate.wait(timeout=2.0))
            time.sleep(0.05)
        finally:
            stream.stop()
        self.assertGreaterEqual(len(received_a), 3)
        self.assertEqual(received_a, received_b)


class DetectionServiceAndApiTests(unittest.IsolatedAsyncioTestCase):
    def _make_runtime_with_images(self, images: list[np.ndarray]) -> StreamRuntime:
        idx = {"i": 0}

        def read_fn(_first_done: threading.Event) -> Frame | None:
            current = images[min(idx["i"], len(images) - 1)]
            idx["i"] += 1
            time.sleep(0.01)
            return make_frame(current, idx["i"])

        stream = StreamRuntime("cam-1", read_fn)
        stream.start()
        deadline = time.monotonic() + 2.0
        while stream.latest_frame() is None and time.monotonic() < deadline:
            time.sleep(0.005)
        return stream

    async def test_live_detection_start_guards_and_state_publish(self) -> None:
        clean = make_paper_image()
        stream = self._make_runtime_with_images([clean])
        fake_cam = FakeCameraService()
        fake_cam.fake_stream = stream
        fake_sio = FakeSocketServer()
        publisher = DetectionEventPublisher(fake_sio)

        service = DetectionService(fake_cam, publisher)
        service.startup()
        try:
            with patch.object(detection_controller, "detection_service", service):
                # Initial status is idle.
                status, _, raw = await asgi_request("GET", "/api/detection/status")
                self.assertEqual(status, 200)
                self.assertFalse(json.loads(raw)["running"])

                # Stale connection returns 409; out-of-bounds ROI returns 422.
                status, _, _ = await asgi_request(
                    "POST",
                    "/api/detection/start",
                    {"device_id": "cam-1", "connection_id": STALE_CONN_ID},
                )
                self.assertEqual(status, 409)

                status, _, _ = await asgi_request(
                    "POST",
                    "/api/detection/start",
                    {
                        "device_id": "cam-1",
                        "connection_id": CONN_ID,
                        "roi": {"x": 300, "y": 200, "width": 100, "height": 100},
                    },
                )
                self.assertEqual(status, 422)

                # Valid start attaches sink, starts detection-worker thread, emits running state and returns 200.
                status, _, raw = await asgi_request(
                    "POST",
                    "/api/detection/start",
                    {
                        "device_id": "cam-1",
                        "connection_id": CONN_ID,
                        "roi": {"x": 20, "y": 10, "width": 200, "height": 150},
                    },
                )
                self.assertEqual(status, 200)
                started = json.loads(raw)
                self.assertTrue(started["running"])
                self.assertEqual(started["state"], "running")
                self.assertEqual(started["roi"], {"x": 20, "y": 10, "width": 200, "height": 150})
                self.assertTrue(
                    any(
                        ev == "detection-state" and data["state"] == "running" and data["running"] is True
                        for ev, data, _ in fake_sio.events
                    )
                )

                # Starting again while already running returns 409.
                status_dup, _, _ = await asgi_request(
                    "POST",
                    "/api/detection/start",
                    {"device_id": "cam-1", "connection_id": CONN_ID},
                )
                self.assertEqual(status_dup, 409)

                # Stop with wrong connection_id returns 409.
                status_bad_stop, _, _ = await asgi_request(
                    "POST",
                    "/api/detection/stop",
                    {"device_id": "cam-1", "connection_id": STALE_CONN_ID},
                )
                self.assertEqual(status_bad_stop, 409)

                # Valid stop returns idle and publishes detection-state(running=False).
                fake_sio.events.clear()
                status_stop, _, raw_stop = await asgi_request(
                    "POST",
                    "/api/detection/stop",
                    {"device_id": "cam-1", "connection_id": CONN_ID},
                )
                self.assertEqual(status_stop, 200)
                stopped = json.loads(raw_stop)
                self.assertFalse(stopped["running"])
                self.assertEqual(stopped["state"], "idle")
                self.assertTrue(
                    any(
                        ev == "detection-state" and data["state"] == "idle" and data["running"] is False
                        for ev, data, _ in fake_sio.events
                    )
                )

                # Stopping again while already idle is idempotent (200 idle).
                status_idle_stop, _, raw_idle = await asgi_request(
                    "POST",
                    "/api/detection/stop",
                    {"device_id": "cam-1", "connection_id": CONN_ID},
                )
                self.assertEqual(status_idle_stop, 200)
                self.assertFalse(json.loads(raw_idle)["running"])

                # Starting again immediately after stop attaches a fresh unique sink and processes frames.
                status_restart, _, _ = await asgi_request(
                    "POST",
                    "/api/detection/start",
                    {"device_id": "cam-1", "connection_id": CONN_ID},
                )
                self.assertEqual(status_restart, 200)
                await asyncio.sleep(0.08)
                status_after, _, raw_after = await asgi_request("GET", "/api/detection/status")
                self.assertEqual(status_after, 200)
                self.assertGreaterEqual(json.loads(raw_after)["processed_frames"], 1)
        finally:
            service.shutdown()
            stream.stop()

    async def test_start_live_with_null_roi_uses_full_frame_and_requires_stream(self) -> None:
        fake_cam = FakeCameraService()
        fake_cam.fake_status = CameraConnectionStatus(connected=False, streaming=False, device_id=None)
        service = DetectionService(fake_cam, DetectionEventPublisher(FakeSocketServer()))
        with self.assertRaises(DetectionConflictError):
            await service.start_live("cam-1", CONN_ID)
        self.assertEqual(RoiRect(x=10, y=20, width=100, height=80).as_tuple(), (10, 20, 100, 80))

        clean = make_paper_image()
        stream = self._make_runtime_with_images([clean])
        fake_cam.fake_status = CameraConnectionStatus(
            connected=True,
            streaming=True,
            device_id="cam-1",
            connection_id=CONN_ID,
        )
        fake_cam.fake_stream = stream
        try:
            started = await service.start_live("cam-1", CONN_ID, roi=None)
            self.assertEqual(started.roi, RoiRect(x=0, y=0, width=320, height=240))
        finally:
            service.shutdown()
            stream.stop()

    async def test_live_worker_processes_frames_reports_fps_and_auto_stops_on_stream_end(self) -> None:
        clean = make_paper_image()
        stream = self._make_runtime_with_images([clean])
        fake_cam = FakeCameraService()
        fake_cam.fake_stream = stream
        fake_sio = FakeSocketServer()
        publisher = DetectionEventPublisher(fake_sio)
        service = DetectionService(fake_cam, publisher)
        service.startup()
        try:
            with patch.object(detection_controller, "detection_service", service):
                def slow_spot(img: np.ndarray) -> np.ndarray:
                    time.sleep(0.035)
                    return img

                with patch(
                    "backend.features.detection.core.detection_engine.run_spot_detection",
                    side_effect=slow_spot,
                ):
                    status, _, _ = await asgi_request(
                        "POST",
                        "/api/detection/start",
                        {"device_id": "cam-1", "connection_id": CONN_ID},
                    )
                    self.assertEqual(status, 200)

                    # Wait past one periodic publish cycle (~250ms) and verify FPS, skip counter and Socket.IO updates.
                    await asyncio.sleep(0.32)
                    status, _, raw = await asgi_request("GET", "/api/detection/status")
                    self.assertEqual(status, 200)
                    running = json.loads(raw)
                    self.assertTrue(running["running"])
                    self.assertGreaterEqual(running["processed_frames"], 2)
                    self.assertGreater(running["skipped_frames"], 0)
                    self.assertGreater(running["input_fps"], 0.0)
                    self.assertGreater(running["processing_fps"], 0.0)
                    self.assertGreater(running["last_elapsed_ms"], 0.0)
                    self.assertGreaterEqual(running["frame_index"], 1)
                    self.assertTrue(
                        any(
                            ev == "detection-state"
                            and data["running"] is True
                            and data["processing_fps"] > 0.0
                            for ev, data, _ in fake_sio.events
                        )
                    )

                # Stopping the camera stream automatically stops the worker and emits idle state.
                fake_sio.events.clear()
                stream.stop()
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if any(
                        ev == "detection-state" and data["running"] is False
                        for ev, data, _ in fake_sio.events
                    ):
                        break
                    await asyncio.sleep(0.02)
                status, _, raw = await asgi_request("GET", "/api/detection/status")
                self.assertEqual(status, 200)
                idle = json.loads(raw)
                self.assertFalse(idle["running"])
                self.assertEqual(idle["state"], "idle")
                self.assertTrue(
                    any(ev == "detection-state" and data["running"] is False for ev, data, _ in fake_sio.events)
                )
        finally:
            service.shutdown()
            stream.stop()


if __name__ == "__main__":
    unittest.main()
