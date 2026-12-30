"""Unit and integration tests for backend detection core, worker, REST API and WebSocket."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import AsyncMock, patch

import cv2
import numpy as np

from backend.features.cameras.schemas import CameraConnectionStatus
from backend.features.cameras.service import CameraService
from backend.features.cameras.stream_runtime import Frame, StreamRuntime
from backend.features.detection import controller as detection_controller
from backend.features.detection.artifacts import ArtifactCache
from backend.features.detection.core.runtime import CapturedFrame, InspectionRuntime
from backend.features.detection.core.settings import capture_background_sample, read_background_reference
from backend.features.detection.errors import DetectionConflictError, DetectionParameterError
from backend.features.detection.events import DetectionEventPublisher
from backend.features.detection.schemas import RoiRect
from backend.features.detection.service import DetectionService
from main import app


def make_paper_image(
    width: int = 320,
    height: int = 240,
    level: int = 190,
    spots: list[tuple[int, int, int]] | None = None,
) -> np.ndarray:
    image = np.full((height, width), level, dtype=np.uint8)
    for cx, cy, radius in spots or ():
        cv2.circle(image, (cx, cy), radius, max(0, level - 85), -1)
    return image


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
    def test_placeholder_pipeline_steps_and_settings_validation(self) -> None:
        clean = make_paper_image()
        roi = (40, 30, 240, 180)
        raw_bg, parsed = capture_background_sample(clean, roi, camera_id="cam-1", frame_index=1)
        self.assertEqual(parsed["schema"], 1)
        self.assertAlmostEqual(parsed["level"], 190.0, delta=1.0)
        self.assertIsNotNone(read_background_reference(raw_bg))

        call_order: list[str] = []

        def fake_paper(img: np.ndarray) -> np.ndarray:
            call_order.append("paper_break")
            return img

        def fake_spot(img: np.ndarray) -> np.ndarray:
            call_order.append("spot_detection")
            return img

        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "settings.json"
            runtime = InspectionRuntime(settings_path=settings_file)

            with (
                patch("backend.features.detection.core.detection_engine.run_paper_break", side_effect=fake_paper),
                patch("backend.features.detection.core.detection_engine.run_spot_detection", side_effect=fake_spot),
            ):
                # 1. Placeholder pipeline runs paper_break then spot_detection without requiring background.
                frame = CapturedFrame(clean, "cam-1", 100, 1, "live", 1700000000000, inspection_roi=roi)
                res = runtime.process(frame, live=True)
                self.assertEqual(call_order, ["paper_break", "spot_detection"])
                self.assertEqual(res.metrics["paper_state"], "PAPER_PRESENT")
                self.assertEqual(res.metrics["inspection_state"], "INSPECTED")
                self.assertEqual(res.metrics["paper_method"], "placeholder")
                self.assertEqual(res.metrics["spot_method"], "placeholder")
                self.assertTrue(res.metrics["inspection_valid"])
                self.assertEqual(res.defects, ())
                self.assertIs(dict(res.spot_stages)["paper_break"], clean)
                self.assertIs(dict(res.spot_stages)["spot_mask"], clean)

                # 2. Duplicate (context, frame_index) returns cached result without re-running steps.
                res_dup = runtime.process(frame, live=True)
                self.assertIs(res_dup, res)
                self.assertEqual(call_order, ["paper_break", "spot_detection"])

            # 3. Configure persists atomically and increments config version.
            cfg = runtime.configure({"background_reference": raw_bg, "use_background_reference": True}, persist=True)
            self.assertEqual(cfg.version, 2)
            self.assertTrue(settings_file.is_file())

            # 4. Invalid settings are rejected.
            with self.assertRaises(ValueError):
                runtime.configure({"spot_close_kernel_size": 4})
            with self.assertRaises(ValueError):
                runtime.configure({"spot_low_threshold_multiplier": 12.0, "spot_high_threshold_multiplier": 5.0})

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

    async def test_end_to_end_background_single_and_guards(self) -> None:
        clean = make_paper_image()
        spotted = make_paper_image(spots=[(160, 120, 7)])
        stream = self._make_runtime_with_images([clean, clean, spotted, spotted, spotted])
        fake_cam = FakeCameraService()
        fake_cam.fake_stream = stream
        fake_sio = FakeSocketServer()
        publisher = DetectionEventPublisher(fake_sio)

        with tempfile.TemporaryDirectory() as tmp:
            service = DetectionService(
                fake_cam,
                publisher,
                settings_path=Path(tmp) / "det.json",
                artifacts=ArtifactCache(max_entries=4),
            )
            service.startup()
            try:
                with patch.object(detection_controller, "detection_service", service):
                    # Stale connection_id returns 409.
                    status, _, _ = await asgi_request(
                        "POST",
                        "/api/detection/inspect",
                        {"device_id": "cam-1", "connection_id": STALE_CONN_ID},
                    )
                    self.assertEqual(status, 409)

                    # Explicit out-of-bounds ROI returns 422 (no silent fallback).
                    status, _, _ = await asgi_request(
                        "POST",
                        "/api/detection/inspect",
                        {
                            "device_id": "cam-1",
                            "connection_id": CONN_ID,
                            "roi": {"x": 300, "y": 200, "width": 100, "height": 100},
                        },
                    )
                    self.assertEqual(status, 422)

                    # Capture background reference on full frame.
                    status, _, raw = await asgi_request(
                        "POST",
                        "/api/detection/background-sample",
                        {"device_id": "cam-1", "connection_id": CONN_ID},
                    )
                    self.assertEqual(status, 200)
                    bg_body = json.loads(raw)
                    self.assertTrue(bg_body["settings"]["use_background_reference"])
                    self.assertIsNotNone(bg_body["background_sample"])

                    # Wait briefly until spotted frame is active, then single inspect.
                    await asyncio.sleep(0.06)
                    status, _, raw = await asgi_request(
                        "POST",
                        "/api/detection/inspect",
                        {"device_id": "cam-1", "connection_id": CONN_ID},
                    )
                    self.assertEqual(status, 200)
                    single = json.loads(raw)
                    self.assertEqual(single["mode"], "single")
                    self.assertEqual(single["paper_state"], "PAPER_PRESENT")
                    self.assertEqual(single["inspection_state"], "INSPECTED")
                    self.assertEqual(single["metrics"]["paper_method"], "placeholder")
                    self.assertEqual(single["metrics"]["spot_method"], "placeholder")
                    self.assertTrue(single["inspection_valid"])
                    self.assertEqual(single["defects"], [])
                    self.assertIn("result", single["stage_urls"])
                    self.assertIn("paper_break", single["stage_urls"])
                    self.assertIn("spot_mask", single["stage_urls"])

                    # Fetch PNG artifacts and verify 404 on unknown ID.
                    for stage_key in ("result", "paper_break", "spot_mask"):
                        status, headers, png_bytes = await asgi_request("GET", single["stage_urls"][stage_key])
                        self.assertEqual(status, 200)
                        self.assertEqual(headers[b"content-type"], b"image/png")
                        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
                    status_404, _, _ = await asgi_request(
                        "GET", "/api/detection/results/" + "0" * 32 + "/artifacts/result"
                    )
                    self.assertEqual(status_404, 404)

                    # Status stays idle without a live worker.
                    status, _, raw = await asgi_request("GET", "/api/detection/status")
                    self.assertEqual(status, 200)
                    self.assertFalse(json.loads(raw)["running"])
            finally:
                service.shutdown()
                stream.stop()
    async def test_invalid_parameter_and_conflict_exceptions(self) -> None:
        fake_cam = FakeCameraService()
        fake_cam.fake_status = CameraConnectionStatus(connected=False, streaming=False, device_id=None)
        service = DetectionService(fake_cam, DetectionEventPublisher(FakeSocketServer()), settings_path=None)
        with self.assertRaises(DetectionConflictError):
            await service.inspect_single("cam-1", CONN_ID)
        with self.assertRaises(DetectionParameterError):
            await service.update_configuration({"paper_accept_ratio": 2.5}, persist=False)
        self.assertEqual(RoiRect(x=10, y=20, width=100, height=80).as_tuple(), (10, 20, 100, 80))


if __name__ == "__main__":
    unittest.main()
