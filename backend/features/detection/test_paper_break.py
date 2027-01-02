"""Unit tests for PaperBreakGuard settings, brightness-band gating, flattening, and hysteresis."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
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
from backend.features.detection.core.detection_engine import DetectEngine
from backend.features.detection.core.paper_break import (
    PaperBreakGuard,
    PaperCheckSettings,
    PaperReferenceSample,
)
from backend.features.detection.errors import DetectionUnavailableError
from backend.features.detection.events import DETECTION_CONFIG_EVENT, DetectionEventPublisher
from backend.features.detection.paper_reference import build_paper_reference_artifacts
from backend.features.detection.repository import DetectionRepository
from backend.features.detection.schemas import RoiRect
from backend.features.detection.service import DetectionService
from main import app

CONN_ID = "a" * 32
CLIENT_UID = "550e8400-e29b-41d4-a716-446655440000"


def make_gray(width: int = 320, height: int = 240, value: int = 190) -> np.ndarray:
    return np.full((height, width), value, dtype=np.uint8)


def make_ref(
    width: int = 320,
    height: int = 240,
    level: float = 190.0,
    sigma: float = 2.0,
    *,
    context_path: Path | None = None,
    context_gray: np.ndarray | None = None,
) -> PaperReferenceSample:
    return PaperReferenceSample(
        level=level,
        sigma=sigma,
        source_width=width,
        source_height=height,
        context_path=context_path,
        context_gray=context_gray,
    )


class PaperCheckSettingsValidationTests(unittest.TestCase):
    def test_rejects_invalid_parameter_types_and_ranges(self) -> None:
        with self.assertRaises(ValueError):
            PaperCheckSettings(paper_check_enabled=1)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            PaperCheckSettings(paper_flatten_enabled="yes")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            PaperCheckSettings(paper_confirm_frames=0)
        with self.assertRaises(ValueError):
            PaperCheckSettings(paper_release_frames=1.5)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            PaperCheckSettings(paper_resize_scale=0.0)
        with self.assertRaises(ValueError):
            PaperCheckSettings(paper_accept_ratio=1.2)
        with self.assertRaises(ValueError):
            PaperCheckSettings(paper_brightness_tolerance=-1.0)
        with self.assertRaises(ValueError):
            PaperReferenceSample(level=0.5, sigma=1.0, source_width=320, source_height=240)


class PaperBreakGuardTests(unittest.TestCase):
    def test_disabled_mode_bypasses_reference_check_and_allows_downstream(self) -> None:
        engine = DetectEngine(PaperCheckSettings(paper_check_enabled=False))
        frame = make_gray()
        spot_calls = {"n": 0}

        def fake_spot(img: np.ndarray) -> np.ndarray:
            spot_calls["n"] += 1
            return img

        with patch("backend.features.detection.core.detection_engine.run_spot_detection", side_effect=fake_spot):
            res = engine.process(frame, roi=(20, 20, 200, 160), paper_reference=None)

        self.assertEqual(res.paper.state, "PAPER_CHECK_DISABLED")
        self.assertTrue(res.paper.allow_downstream)
        self.assertEqual(spot_calls["n"], 1)
        self.assertIs(res.image, frame)

    def test_missing_inputs_and_size_mismatch_block_downstream(self) -> None:
        guard = PaperBreakGuard()
        frame = make_gray(320, 240, 190)
        ref = make_ref(320, 240, 190.0)

        r_no_ref = guard.process(frame, (0, 0, 320, 240), None)
        self.assertEqual(r_no_ref.state, "PAPER_REFERENCE_REQUIRED")
        self.assertFalse(r_no_ref.allow_downstream)

        r_no_roi = guard.process(frame, None, ref)
        self.assertEqual(r_no_roi.state, "PAPER_ROI_REQUIRED")
        self.assertFalse(r_no_roi.allow_downstream)

        r_bad_roi = guard.process(frame, (300, 200, 50, 50), ref)
        self.assertEqual(r_bad_roi.state, "PAPER_ROI_INVALID")
        self.assertFalse(r_bad_roi.allow_downstream)

        r_mismatch = guard.process(make_gray(640, 480, 190), (0, 0, 640, 480), ref)
        self.assertEqual(r_mismatch.state, "PAPER_REFERENCE_MISMATCH")
        self.assertFalse(r_mismatch.allow_downstream)

    def test_brightness_band_confirm_and_release_hysteresis(self) -> None:
        settings = PaperCheckSettings(
            paper_check_enabled=True,
            paper_resize_scale=0.5,
            paper_confirm_frames=2,
            paper_release_frames=3,
            paper_brightness_tolerance=18.0,
            paper_accept_ratio=0.90,
        )
        engine = DetectEngine(settings)
        roi = (40, 40, 200, 160)
        ref = make_ref(320, 240, level=190.0)
        clean = make_gray(320, 240, 192)
        broken = make_gray(320, 240, 192)
        broken[40:200, 40:240] = 60  # Dark belt inside ROI -> break candidate.
        spot_calls = {"n": 0}

        def fake_spot(img: np.ndarray) -> np.ndarray:
            spot_calls["n"] += 1
            return img

        with patch("backend.features.detection.core.detection_engine.run_spot_detection", side_effect=fake_spot):
            # 1. Clean frame -> PAPER_PRESENT, downstream runs, original image returned untouched.
            r1 = engine.process(clean, roi=roi, paper_reference=ref)
            self.assertEqual(r1.paper.state, "PAPER_PRESENT")
            self.assertAlmostEqual(r1.paper.accepted_ratio, 1.0)
            self.assertEqual(r1.paper.brightness_range, (172.0, 208.0))
            self.assertFalse(r1.paper.candidate)
            self.assertTrue(r1.paper.allow_downstream)
            self.assertIs(r1.image, clean)
            self.assertEqual(spot_calls["n"], 1)

            # 2. First bad frame (< confirm_frames=2) -> candidate=True, still PAPER_PRESENT.
            r2 = engine.process(broken, roi=roi, paper_reference=ref)
            self.assertEqual(r2.paper.state, "PAPER_PRESENT")
            self.assertTrue(r2.paper.candidate)
            self.assertAlmostEqual(r2.paper.accepted_ratio, 0.0)
            self.assertEqual(spot_calls["n"], 2)

            # 3. Second consecutive bad frame -> PAPER_BREAK_SUSPECTED, downstream blocked!
            r3 = engine.process(broken, roi=roi, paper_reference=ref)
            self.assertEqual(r3.paper.state, "PAPER_BREAK_SUSPECTED")
            self.assertFalse(r3.paper.allow_downstream)
            self.assertEqual(spot_calls["n"], 2)
            self.assertIs(r3.image, broken)

            # 4. First & second clean frames (< release_frames=3) -> stays PAPER_BREAK_SUSPECTED.
            r4 = engine.process(clean, roi=roi, paper_reference=ref)
            r5 = engine.process(clean, roi=roi, paper_reference=ref)
            self.assertEqual(r4.paper.state, "PAPER_BREAK_SUSPECTED")
            self.assertEqual(r5.paper.state, "PAPER_BREAK_SUSPECTED")
            self.assertEqual(spot_calls["n"], 2)

            # 5. Third consecutive clean frame -> recovers to PAPER_PRESENT and resumes downstream!
            r6 = engine.process(clean, roi=roi, paper_reference=ref)
            self.assertEqual(r6.paper.state, "PAPER_PRESENT")
            self.assertTrue(r6.paper.allow_downstream)
            self.assertEqual(spot_calls["n"], 3)

    def test_illumination_flattening_compensates_vignetting_from_context_file(self) -> None:
        # Simulate uneven illumination: bright center (200), dim left/right edges (130) -> raw band fails!
        w, h = 400, 200
        xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)
        profile = (200.0 - 70.0 * (xs * xs)).clip(20, 255).astype(np.uint8)
        vignetted = np.broadcast_to(profile, (h, w)).copy()
        roi = (0, 0, w, h)

        # Without flattening, large dark edges fall outside [182, 218] and trigger PAPER_BREAK_SUSPECTED.
        raw_guard = PaperBreakGuard(PaperCheckSettings(
            paper_resize_scale=0.25,
            paper_confirm_frames=1,
            paper_brightness_tolerance=18.0,
            paper_accept_ratio=0.90,
            paper_flatten_enabled=False,
        ))
        raw_res = raw_guard.process(vignetted, roi, make_ref(w, h, level=200.0))
        self.assertEqual(raw_res.state, "PAPER_BREAK_SUSPECTED")

        # With flattening enabled and context_path missing -> PAPER_FLATTEN_REFERENCE_REQUIRED.
        flat_guard = PaperBreakGuard(PaperCheckSettings(
            paper_resize_scale=0.25,
            paper_confirm_frames=1,
            paper_brightness_tolerance=18.0,
            paper_accept_ratio=0.90,
            paper_flatten_enabled=True,
        ))
        missing_res = flat_guard.process(vignetted, roi, make_ref(w, h, level=200.0))
        self.assertEqual(missing_res.state, "PAPER_FLATTEN_REFERENCE_REQUIRED")

        # With context.png on disk matching the vignetting field -> flattened ROI passes PAPER_PRESENT!
        with tempfile.TemporaryDirectory() as tmp:
            ctx_path = Path(tmp) / "context.png"
            cv2.imwrite(str(ctx_path), vignetted)
            flat_ref = make_ref(w, h, level=200.0, context_path=ctx_path)
            flat_res = flat_guard.process(vignetted, roi, flat_ref)
            self.assertEqual(flat_res.state, "PAPER_PRESENT")
            self.assertGreaterEqual(flat_res.accepted_ratio, 0.95)
            self.assertIsNotNone(flat_res.flattened)
            self.assertIsNotNone(flat_res.illumination_gain)

    def test_bgr_three_channel_frame_is_supported(self) -> None:
        guard = PaperBreakGuard(PaperCheckSettings(paper_resize_scale=0.5, paper_confirm_frames=1))
        bgr = np.full((120, 160, 3), 185, dtype=np.uint8)
        res = guard.process(bgr, (10, 10, 100, 80), make_ref(160, 120, level=185.0))
        self.assertEqual(res.state, "PAPER_PRESENT")
        self.assertAlmostEqual(res.accepted_ratio, 1.0)

    def test_non_consecutive_hysteresis_and_identical_configure_preservation(self) -> None:
        settings = PaperCheckSettings(
            paper_resize_scale=0.5,
            paper_confirm_frames=2,
            paper_release_frames=3,
            paper_brightness_tolerance=15.0,
            paper_accept_ratio=0.90,
        )
        guard = PaperBreakGuard(settings)
        roi = (0, 0, 100, 80)
        ref = make_ref(100, 80, level=190.0)
        clean = make_gray(100, 80, 190)
        broken = make_gray(100, 80, 40)

        # Single bad frame followed by clean frame resets candidate counter.
        self.assertEqual(guard.process(broken, roi, ref).state, "PAPER_PRESENT")
        self.assertEqual(guard.process(clean, roi, ref).state, "PAPER_PRESENT")
        self.assertEqual(guard.process(broken, roi, ref).state, "PAPER_PRESENT")
        # Identical configure() must not wipe counter, so the next bad frame confirms break.
        self.assertFalse(guard.configure(PaperCheckSettings(**asdict(settings))))
        self.assertEqual(guard.process(broken, roi, ref).state, "PAPER_BREAK_SUSPECTED")

        # Two clean frames interrupted by a bad frame must not release prematurely.
        self.assertEqual(guard.process(clean, roi, ref).state, "PAPER_BREAK_SUSPECTED")
        self.assertEqual(guard.process(clean, roi, ref).state, "PAPER_BREAK_SUSPECTED")
        self.assertEqual(guard.process(broken, roi, ref).state, "PAPER_BREAK_SUSPECTED")
        self.assertEqual(guard.process(clean, roi, ref).state, "PAPER_BREAK_SUSPECTED")
        self.assertEqual(guard.process(clean, roi, ref).state, "PAPER_BREAK_SUSPECTED")
        self.assertEqual(guard.process(clean, roi, ref).state, "PAPER_PRESENT")

    def test_sub_roi_flattening_downscaled_unicode_path_and_fractional_level(self) -> None:
        # 800x600 frame with uneven illumination, downscaled 320x240 context stored in Unicode path,
        # non-zero sub-ROI, and fractional .5 median with tolerance=0.0 on flattened float32 output.
        w, h = 800, 600
        xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)
        profile = (190.5 - 50.0 * (xs * xs)).clip(20, 255).astype(np.uint8)
        frame = np.broadcast_to(profile, (h, w)).copy()
        downscaled_ctx = cv2.resize(frame, (320, 240), interpolation=cv2.INTER_AREA)
        sub_roi = (120, 80, 560, 420)

        with tempfile.TemporaryDirectory() as tmp:
            unicode_dir = Path(tmp) / "Mẫu giấy sạch"
            unicode_dir.mkdir(parents=True, exist_ok=True)
            ctx_path = unicode_dir / "context.png"
            ok, encoded = cv2.imencode(".png", downscaled_ctx)
            self.assertTrue(ok)
            ctx_path.write_bytes(encoded.tobytes())

            guard = PaperBreakGuard(PaperCheckSettings(
                paper_resize_scale=0.25,
                paper_confirm_frames=1,
                paper_brightness_tolerance=12.0,
                paper_accept_ratio=0.90,
                paper_flatten_enabled=True,
            ))
            res = guard.process(frame, sub_roi, make_ref(w, h, level=190.5, context_path=ctx_path))
            self.assertEqual(res.state, "PAPER_PRESENT")
            self.assertGreaterEqual(res.accepted_ratio, 0.95)

        # Flat float32 image at .5 median with tolerance < 0.5 (ceil=191 > floor=190) must not collapse.
        uniform = make_gray(200, 160, 190)
        flat_ctx = np.full((160, 200, 1), 190, dtype=np.uint8)
        narrow_tol_guard = PaperBreakGuard(PaperCheckSettings(
            paper_resize_scale=0.5,
            paper_confirm_frames=1,
            paper_brightness_tolerance=0.2,
            paper_accept_ratio=0.95,
            paper_flatten_enabled=True,
        ))
        narrow_res = narrow_tol_guard.process(
            uniform,
            (20, 20, 160, 120),
            make_ref(200, 160, level=190.5, context_gray=flat_ctx),
        )
        self.assertEqual(narrow_res.state, "PAPER_PRESENT")
        self.assertAlmostEqual(narrow_res.accepted_ratio, 1.0)

        # Mutating in-memory context_gray must invalidate illumination cache (content hash, not id()).
        flat_ctx.fill(95)  # Half brightness -> gain ~2.0 -> flattened ~381 -> outside band -> break.
        mutated_res = narrow_tol_guard.process(
            uniform,
            (20, 20, 160, 120),
            make_ref(200, 160, level=190.5, context_gray=flat_ctx),
        )
        self.assertEqual(mutated_res.state, "PAPER_BREAK_SUSPECTED")


def _make_camera() -> CameraSummary:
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


class _FakeSocketServer:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict, str | None]] = []

    async def emit(self, event: str, data: dict, to: str | None = None) -> None:
        self.events.append((event, data, to))


class _FakeDetectionRepo(DetectionRepository):
    def __init__(self) -> None:
        self.params: dict[str, dict] = {}
        self.versions: dict[str, int] = {}

    def is_available(self) -> bool:
        return True

    async def get_active_params(self, camera_key: str) -> tuple[dict, int] | None:
        if camera_key not in self.params:
            return None
        return dict(self.params[camera_key]), self.versions[camera_key]

    async def save_paper_reference(
        self,
        device: CameraSummary,
        reference: dict | None,
        *,
        client_uid: str | None = None,
    ) -> tuple[bool, int]:
        del client_uid
        key = build_camera_key(device)
        assert key is not None
        current = dict(self.params.get(key, {}))
        if reference is None:
            current.pop("paper_reference", None)
        else:
            current["paper_reference"] = dict(reference)
        version = self.versions.get(key, 0) + 1
        self.params[key] = current
        self.versions[key] = version
        return True, version

    async def save_paper_check_config(
        self,
        device: CameraSummary,
        paper_check: dict,
        *,
        client_uid: str | None = None,
    ) -> tuple[bool, int]:
        del client_uid
        key = build_camera_key(device)
        assert key is not None
        current = dict(self.params.get(key, {}))
        current["paper_check"] = dict(paper_check)
        version = self.versions.get(key, 0) + 1
        self.params[key] = current
        self.versions[key] = version
        return True, version


class _FakeCameraService(CameraService):
    def __init__(self, camera: CameraSummary, stream: StreamRuntime) -> None:
        super().__init__()
        self.camera = camera
        self.stream = stream

    async def connection_status(self) -> CameraConnectionStatus:
        return CameraConnectionStatus(
            connected=True,
            streaming=True,
            device_id=self.camera.device_id,
            connection_id=CONN_ID,
        )

    async def current_stream(self) -> StreamRuntime | None:
        return self.stream

    async def confirmed_camera_summary(self, device_id: str, connection_id: str) -> CameraSummary:
        if device_id != self.camera.device_id or connection_id != CONN_ID:
            raise CameraConflictError("The confirmed camera connection is no longer active.")
        return self.camera

    async def confirmed_active_stream(
        self,
        device_id: str,
        connection_id: str,
    ) -> tuple[CameraSummary, StreamRuntime, Frame]:
        if device_id != self.camera.device_id or connection_id != CONN_ID:
            raise CameraConflictError("The confirmed camera connection is no longer active.")
        if not self.stream.running:
            raise CameraConflictError("Start camera acquisition before running detection.")
        latest = self.stream.latest_frame()
        if latest is None:
            raise CameraConflictError("Waiting for the first camera frame before running detection.")
        return self.camera, self.stream, latest


async def _asgi_request(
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
    raw_body = b"".join(e.get("body", b"") for e in events if e["type"] == "http.response.body")
    return start["status"], json.loads(raw_body) if raw_body else {}


class DetectionConfigAndLivePaperGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_config_crud_live_paper_telemetry_and_hot_reload(self) -> None:
        camera = _make_camera()
        camera_key = build_camera_key(camera)
        assert camera_key is not None
        frame_holder = {"img": make_gray(320, 240, 192), "index": 0}

        def read_fn(_ready: threading.Event) -> Frame | None:
            frame_holder["index"] += 1
            img = frame_holder["img"]
            time.sleep(0.01)
            return Frame(
                frame_index=frame_holder["index"],
                captured_at_unix_ms=1_735_440_000_000 + frame_holder["index"] * 10,
                width=img.shape[1],
                height=img.shape[0],
                pixel_format="mono8",
                pixels=img.tobytes(),
                fps=30.0,
            )

        stream = StreamRuntime(camera.device_id, read_fn)
        stream.start()
        deadline = time.monotonic() + 2.0
        while stream.latest_frame() is None and time.monotonic() < deadline:
            await asyncio.sleep(0.005)

        fake_cam = _FakeCameraService(camera, stream)
        fake_repo = _FakeDetectionRepo()
        fake_sio = _FakeSocketServer()
        publisher = DetectionEventPublisher(fake_sio)

        with tempfile.TemporaryDirectory() as tmp:
            artifacts_dir = Path(tmp)
            # Persist a clean paper reference for level=192 on 320x240.
            ref_frame = stream.latest_frame()
            assert ref_frame is not None
            ref_meta = build_paper_reference_artifacts(
                ref_frame,
                RoiRect(x=20, y=20, width=120, height=100),
                camera_key,
                base_dir=artifacts_dir,
            )
            await fake_repo.save_paper_reference(camera, ref_meta)

            service = DetectionService(
                cameras=fake_cam,
                events=publisher,
                repository=fake_repo,
                artifacts_dir=artifacts_dir,
            )
            try:
                with patch.object(detection_controller, "detection_service", service):
                    query = urlencode({"device_id": camera.device_id, "connection_id": CONN_ID})

                    # 1. GET config returns defaults before any paper_check section is saved.
                    status, body = await _asgi_request("GET", "/api/detection/config", query=query)
                    self.assertEqual(status, 200)
                    self.assertTrue(body["paper_check"]["paper_check_enabled"])
                    self.assertEqual(body["paper_check"]["paper_brightness_tolerance"], 18.0)

                    # 2. PUT config persists settings, keeps paper_reference intact, and emits Socket.IO.
                    put_status, put_body = await _asgi_request(
                        "PUT",
                        "/api/detection/config",
                        {
                            "device_id": camera.device_id,
                            "connection_id": CONN_ID,
                            "paper_check": {
                                "paper_check_enabled": True,
                                "paper_resize_scale": 0.25,
                                "paper_confirm_frames": 2,
                                "paper_release_frames": 2,
                                "paper_brightness_tolerance": 15.0,
                                "paper_accept_ratio": 0.90,
                                "paper_flatten_enabled": False,
                            },
                        },
                        headers=[(b"x-client-id", CLIENT_UID.encode("ascii"))],
                    )
                    self.assertEqual(put_status, 200)
                    self.assertEqual(put_body["paper_check"]["paper_brightness_tolerance"], 15.0)
                    ev_name, ev_data, _ = fake_sio.events[-1]
                    self.assertEqual(ev_name, DETECTION_CONFIG_EVENT)
                    self.assertEqual(ev_data["device_id"], camera.device_id)
                    self.assertEqual(ev_data["connection_id"], CONN_ID)
                    self.assertEqual(ev_data["version"], put_body["version"])
                    self.assertEqual(ev_data["paper_check"]["paper_brightness_tolerance"], 15.0)
                    self.assertIn("paper_reference", fake_repo.params[camera_key])

                    # 3. Partial PUT, bool-as-number coercion, and wrong session are rejected strictly.
                    partial_status, _ = await _asgi_request(
                        "PUT",
                        "/api/detection/config",
                        {
                            "device_id": camera.device_id,
                            "connection_id": CONN_ID,
                            "paper_check": {"paper_check_enabled": False},
                        },
                    )
                    self.assertEqual(partial_status, 422)

                    bool_coerce_status, _ = await _asgi_request(
                        "PUT",
                        "/api/detection/config",
                        {
                            "device_id": camera.device_id,
                            "connection_id": CONN_ID,
                            "paper_check": {
                                "paper_check_enabled": True,
                                "paper_resize_scale": 0.25,
                                "paper_confirm_frames": True,
                                "paper_release_frames": 2,
                                "paper_brightness_tolerance": 15.0,
                                "paper_accept_ratio": 0.90,
                                "paper_flatten_enabled": False,
                            },
                        },
                    )
                    self.assertEqual(bool_coerce_status, 422)

                    stale_query = urlencode({"device_id": camera.device_id, "connection_id": "b" * 32})
                    conflict_status, _ = await _asgi_request("GET", "/api/detection/config", query=stale_query)
                    self.assertEqual(conflict_status, 409)

                    # 4. Start Live Detect -> reports PAPER_PRESENT + ratio 1.0 + brightness range [177, 207].
                    start_status, _ = await _asgi_request(
                        "POST",
                        "/api/detection/start",
                        {"device_id": camera.device_id, "connection_id": CONN_ID},
                    )
                    self.assertEqual(start_status, 200)
                    deadline = time.monotonic() + 2.0
                    running = {}
                    while time.monotonic() < deadline:
                        _, running = await _asgi_request("GET", "/api/detection/status")
                        if running.get("paper_state") == "PAPER_PRESENT":
                            break
                        await asyncio.sleep(0.015)
                    self.assertEqual(running["paper_state"], "PAPER_PRESENT")
                    self.assertAlmostEqual(running["paper_accepted_ratio"], 1.0)
                    self.assertAlmostEqual(running["paper_accept_ratio"], 0.90)
                    self.assertEqual(running["paper_brightness_range"], [177.0, 207.0])
                    self.assertEqual(running["paper_confirm_frames"], 2)
                    self.assertEqual(running["paper_release_frames"], 2)
                    self.assertFalse(running["paper_flatten_applied"])
                    self.assertTrue(running["paper_allow_downstream"])
                    self.assertEqual(running["paper_resize_shape"], [80, 60])

                    # 5. Switch stream to dark frames -> transitions to PAPER_BREAK_SUSPECTED.
                    frame_holder["img"] = make_gray(320, 240, 50)
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline:
                        _, running = await _asgi_request("GET", "/api/detection/status")
                        if running.get("paper_state") == "PAPER_BREAK_SUSPECTED":
                            break
                        await asyncio.sleep(0.015)
                    self.assertEqual(running["paper_state"], "PAPER_BREAK_SUSPECTED")
                    self.assertFalse(running["paper_allow_downstream"])

                    # 6. Hot-reload PUT config turning paper_check_enabled=False -> immediately becomes PAPER_CHECK_DISABLED.
                    toggle_status, _ = await _asgi_request(
                        "PUT",
                        "/api/detection/config",
                        {
                            "device_id": camera.device_id,
                            "connection_id": CONN_ID,
                            "paper_check": {
                                "paper_check_enabled": False,
                                "paper_resize_scale": 0.25,
                                "paper_confirm_frames": 2,
                                "paper_release_frames": 2,
                                "paper_brightness_tolerance": 15.0,
                                "paper_accept_ratio": 0.90,
                                "paper_flatten_enabled": False,
                            },
                        },
                    )
                    self.assertEqual(toggle_status, 200)
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline:
                        _, running = await _asgi_request("GET", "/api/detection/status")
                        if running.get("paper_state") == "PAPER_CHECK_DISABLED":
                            break
                        await asyncio.sleep(0.015)
                    self.assertEqual(running["paper_state"], "PAPER_CHECK_DISABLED")
                    self.assertTrue(running["paper_allow_downstream"])
            finally:
                service.shutdown()
                stream.stop()

    async def test_db_outage_503_no_path_leak_and_idle_frame_hot_reload(self) -> None:
        camera = _make_camera()
        camera_key = build_camera_key(camera)
        assert camera_key is not None
        gate = threading.Event()
        sent = {"count": 0}

        def read_fn(_ready: threading.Event) -> Frame | None:
            if sent["count"] == 0:
                sent["count"] += 1
                img = make_gray(320, 240, 190)
                return Frame(
                    frame_index=1,
                    captured_at_unix_ms=1_735_440_000_000,
                    width=320,
                    height=240,
                    pixel_format="mono8",
                    pixels=img.tobytes(),
                    fps=30.0,
                )
            gate.wait(0.05)
            return None

        stream = StreamRuntime(camera.device_id, read_fn)
        stream.start()
        deadline = time.monotonic() + 2.0
        while stream.latest_frame() is None and time.monotonic() < deadline:
            await asyncio.sleep(0.005)

        fake_cam = _FakeCameraService(camera, stream)
        fake_repo = _FakeDetectionRepo()
        fake_sio = _FakeSocketServer()
        service = DetectionService(
            cameras=fake_cam,
            events=DetectionEventPublisher(fake_sio),
            repository=fake_repo,
        )
        try:
            with patch.object(detection_controller, "detection_service", service):
                query = urlencode({"device_id": camera.device_id, "connection_id": CONN_ID})

                # 1. Start without reference -> immediately reports PAPER_REFERENCE_REQUIRED (no green Running flash).
                start_status, started = await _asgi_request(
                    "POST",
                    "/api/detection/start",
                    {"device_id": camera.device_id, "connection_id": CONN_ID},
                )
                self.assertEqual(start_status, 200)
                self.assertEqual(started["paper_state"], "PAPER_REFERENCE_REQUIRED")
                self.assertFalse(started["paper_allow_downstream"])

                # 2. Hot-reload PUT config while NO new frames arrive -> worker still updates telemetry immediately!
                put_status, _ = await _asgi_request(
                    "PUT",
                    "/api/detection/config",
                    {
                        "device_id": camera.device_id,
                        "connection_id": CONN_ID,
                        "paper_check": {
                            "paper_check_enabled": False,
                            "paper_resize_scale": 0.2,
                            "paper_confirm_frames": 5,
                            "paper_release_frames": 7,
                            "paper_brightness_tolerance": 20.0,
                            "paper_accept_ratio": 0.85,
                            "paper_flatten_enabled": False,
                        },
                    },
                )
                self.assertEqual(put_status, 200)
                deadline = time.monotonic() + 1.5
                running = {}
                while time.monotonic() < deadline:
                    _, running = await _asgi_request("GET", "/api/detection/status")
                    if running.get("paper_state") == "PAPER_CHECK_DISABLED":
                        break
                    await asyncio.sleep(0.015)
                self.assertEqual(running["paper_state"], "PAPER_CHECK_DISABLED")
                self.assertTrue(running["paper_allow_downstream"])
                self.assertEqual(running["paper_confirm_frames"], 5)
                self.assertEqual(running["paper_release_frames"], 7)

                # 3. DB read failure raises 503 instead of silently returning defaults (and raw OSError hides paths).
                with patch.object(
                    fake_repo,
                    "get_active_params",
                    side_effect=DetectionUnavailableError("Detection database is temporarily unavailable."),
                ):
                    err_status, err_body = await _asgi_request("GET", "/api/detection/config", query=query)
                    self.assertEqual(err_status, 503)
                    self.assertEqual(err_body["detail"], "Detection database is temporarily unavailable.")

                with patch.object(
                    fake_repo,
                    "get_active_params",
                    side_effect=OSError(r"D:\secret\internal\path\denied"),
                ):
                    leak_status, leak_body = await _asgi_request("GET", "/api/detection/config", query=query)
                    self.assertEqual(leak_status, 503)
                    self.assertNotIn("secret", leak_body["detail"])
                    self.assertEqual(leak_body["detail"], "Detection configuration unavailable.")
        finally:
            gate.set()
            service.shutdown()
            stream.stop()

    async def test_repository_raises_unavailable_on_timeout_and_preserves_sections(self) -> None:
        repo = DetectionRepository()

        async def _timeout_session():
            raise asyncio.TimeoutError("MySQL timed out")
            yield  # pragma: no cover

        with (
            patch("backend.features.detection.repository.current_engine", return_value=object()),
            patch("backend.features.detection.repository.get_db_session", side_effect=_timeout_session),
        ):
            with self.assertRaises(DetectionUnavailableError):
                await repo.get_active_params("GigE:PYSIM0001")
            with self.assertRaises(DetectionUnavailableError):
                await repo.save_paper_check_config(_make_camera(), {"paper_check_enabled": True})


if __name__ == "__main__":
    unittest.main()
