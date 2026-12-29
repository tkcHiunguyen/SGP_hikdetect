import asyncio
import ctypes
import json
import unittest
from dataclasses import asdict
from ipaddress import IPv4Address
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, Mock, call, patch
from urllib.parse import urlencode

from main import app
from vendor.hikrobot_mvs.MvImport import CameraParams_header as camera_types
from vendor.hikrobot_mvs.MvImport import MvErrorDefine_const as sdk_errors
from ...socket import socket_server
from . import controller, mvs, tasks
from .auto_exposure import SAMPLE_FRAME_INTERVAL, AutoExposure
from .events import camera_events
from .recorder import RecordingFileManager, VideoRecorder, find_ffmpeg
from .router import camera_router
from .schemas import AutoExposureStatusResponse, CameraConnectionStatus, ConnectDeviceRequest
from .service import CameraService, camera_service
from .stream_runtime import Frame, StreamRuntime

OFFLINE = {"connected": False, "device_id": None, "connection_id": None, "streaming": False}
QUALITY = {"exposure_us": 200, "gain_db": 2, "frame_rate": 60}
AUTO_EXPOSURE_OFF = {"enabled": False, "target_gray": 110, "mean_gray": None, "exposure_us": None, "status": "off"}


async def camera_request(payload=None, action=None, *, query=None):
    """Run FastAPI in process, without starting the real SDK auto-scan."""
    is_get = payload is None
    scope = {
        "type": "http", "method": "GET" if is_get else "POST", "query_string": urlencode(query or {}).encode(),
        "path": "/api/camera/" + (action or ("scan-devices" if is_get else "connect-device")),
        "headers": [(b"content-type", b"application/json")],
    }
    receive = AsyncMock(return_value={"type": "http.request", "body": json.dumps(payload).encode()})
    send = AsyncMock()
    await app(scope, receive, send)
    start, body = [event.args[0] for event in send.await_args_list]
    return start["status"], json.loads(body["body"])


class CameraConnectTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        rows = (camera_types.MV_CC_DEVICE_INFO * 3)()
        for i, layer in enumerate((camera_types.MV_GIGE_DEVICE, camera_types.MV_GENTL_GIGE_DEVICE)):
            rows[i].nTLayerType = layer
            rows[i].nMacAddrLow = i + 1
            rows[i].SpecialInfo.stGigEInfo.nCurrentIp = int(IPv4Address("192.0.2.1")) + i
        rows[2].nTLayerType = camera_types.MV_USB_DEVICE
        rows[2].SpecialInfo.stUsb3VInfo.chSerialNumber[:2] = b"U1"

        def scan(mask, devices):
            devices.nDeviceNum = len(rows)
            for i, row in enumerate(rows):
                devices.pDeviceInfo[i] = ctypes.pointer(row)
            return 0

        self.factory = Mock()
        self.factory.MV_CC_EnumDevices.side_effect = scan
        self.factory.MV_CC_Finalize.return_value = 0
        self.camera = self.factory.return_value
        self.camera.MV_CC_CreateHandle.return_value = 0
        self.camera.MV_CC_OpenDevice.return_value = 0
        self.camera.MV_CC_IsDeviceConnected.return_value = True
        self.packet_size = 1500

        def read_packet(key, node):
            self.assertEqual(key, "GevSCPSPacketSize")
            node.nCurValue, node.nMin, node.nMax, node.nInc = self.packet_size, 576, 9000, 4
            return 0

        def set_packet(key, value):
            self.assertEqual(key, "GevSCPSPacketSize")
            self.packet_size = value
            return 0

        self.camera.MV_CC_GetIntValueEx.side_effect = read_packet
        self.camera.MV_CC_GetOptimalPacketSize.return_value = self.packet_size
        self.camera.MV_CC_SetIntValue.side_effect = set_packet
        self.camera.MV_CC_SetGrabStrategy.return_value = 0
        self.camera.MV_CC_StartGrabbing.return_value = 0
        self.camera.MV_CC_StopGrabbing.return_value = 0
        self.camera.MV_CC_FreeImageBuffer.return_value = 0
        self.camera.MV_CC_CloseDevice.return_value = 0
        self.camera.MV_CC_DestroyHandle.return_value = 0
        self.camera.MV_CC_SetEnumValueByString.return_value = 0
        self.camera.MV_CC_SetCommandValue.return_value = 0
        self._mock_image_quality()
        storage = TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        for fixture in (
            patch.object(mvs, "_PACKET_DIR", Path(storage.name)),
            patch.object(controller, "camera_service", CameraService()),
            patch.object(camera_types, "MvCamera", self.factory, create=True),
            patch.multiple(camera_types, create=True, MV_E_CALLORDER=sdk_errors.MV_E_CALLORDER,
                           MV_E_NODATA=sdk_errors.MV_E_NODATA, MV_E_ABNORMAL_IMAGE=sdk_errors.MV_E_ABNORMAL_IMAGE),
            patch.multiple(mvs, _sdk=camera_types, _active_camera=None, _pending_destroy=None, _stream=None, _grabbing=False,
                           _device_info_by_id={}),
        ):
            fixture.start()
            self.addCleanup(fixture.stop)
        self.addCleanup(mvs.close_sdk)
        status, devices = await camera_request()
        self.assertEqual(status, 200)
        self.gige, self.gentl, self.usb = devices

    async def _connect(self, device):
        status, body = await camera_request(device)
        self.assertEqual(status, 200)
        self.assertRegex(body["connection_id"], r"^[0-9a-f]{32}$")
        return {"device_id": device["device_id"], "connection_id": body["connection_id"]}

    async def _start_stream(self, device):
        connection = await self._connect(device)
        self.camera.MV_CC_GetImageBuffer.side_effect = lambda *_: Event().wait(0.01) or sdk_errors.MV_E_NODATA
        self.assertEqual(await camera_request({"device_id": device["device_id"]}, "start-stream"),
                         (200, dict(connection, connected=True, streaming=True)))
        return connection

    async def test_image_quality_reads_settings_and_access_without_interrupting_acquisition(self):
        session = await self._start_stream(self.gige)
        nodes = {"ExposureTime": (850.5, 10, 20000), "Gain": (0, 0, 24), "AcquisitionFrameRate": (60, 1, 80)}

        def read_float(key, node):
            node.fCurValue, node.fMin, node.fMax = nodes[key]
            return 0

        def read_access(key, mode):
            mode.value = camera_types.AM_RO if key == "ExposureTime" else camera_types.AM_RW
            return 0

        def read_auto(key, mode):
            self.assertEqual(key, "ExposureAuto")
            mode.nCurValue = camera_types.MV_EXPOSURE_AUTO_MODE_CONTINUOUS
            return 0

        self.camera.MV_CC_GetFloatValue.side_effect = read_float
        self.camera.MV_XML_GetNodeAccessMode.side_effect = read_access
        self.camera.MV_CC_GetEnumValue.side_effect = read_auto
        self.assertEqual(await camera_request(action="image-quality", query=session), (200, {
            **session, "auto_exposure": True, "app_auto_exposure": AUTO_EXPOSURE_OFF,
            "exposure_us": {"value": 850.5, "min": 10, "max": 20000, "step": None, "writable": False},
            "gain_db": {"value": 0, "min": 0, "max": 24, "step": None, "writable": True},
            "frame_rate": {"value": 60, "min": 1, "max": 80, "step": None, "writable": True},
        }))
        self.assertTrue(mvs.current_stream().running)
        self.camera.MV_CC_StopGrabbing.assert_not_called()
        self.camera.MV_CC_SetFloatValue.assert_not_called()
        self.camera.MV_CC_SetEnumValue.assert_not_called()
        self.factory.MV_CC_EnumDevices.assert_called_once()

    async def test_image_quality_isolates_bad_nodes_and_never_infers_write_access(self):
        session = await self._connect(self.usb)

        def read_float(key, node):
            if key == "ExposureTime":
                return sdk_errors.MV_E_SUPPORT
            node.fCurValue, node.fMin, node.fMax = 2, 0, 24 if key == "Gain" else float("nan")
            return 0

        self.camera.MV_CC_GetFloatValue.side_effect = read_float
        self.camera.MV_XML_GetNodeAccessMode.side_effect = OSError()
        self.camera.MV_CC_GetEnumValue.return_value = sdk_errors.MV_E_SUPPORT
        self.assertEqual(await camera_request(action="image-quality", query=session), (200, {
            **session, "auto_exposure": None, "app_auto_exposure": AUTO_EXPOSURE_OFF,
            "exposure_us": None, "frame_rate": None,
            "gain_db": {"value": 2, "min": 0, "max": 24, "step": None, "writable": False},
        }))
        self.camera.MV_CC_GetFloatValue.side_effect = OSError()
        self.assertEqual((await camera_request(action="image-quality", query=session))[0], 503)
        self.camera.MV_CC_StartGrabbing.assert_not_called()
        self.camera.MV_CC_CloseDevice.assert_not_called()

    def _mock_image_quality(self):
        nodes = {"ExposureTime": [200, 45, 981003], "Gain": [2, 0, 24], "AcquisitionFrameRate": [60, 1, 100000]}

        def read_float(key, node):
            if key not in nodes:
                return sdk_errors.MV_E_SUPPORT
            node.fCurValue, node.fMin, node.fMax = nodes[key]
            return 0

        def set_float(key, value):
            nodes[key][0] = round(value, 1)
            return 0

        def read_access(key, mode):
            mode.value = camera_types.AM_RW
            return 0

        self.camera.MV_CC_GetFloatValue.side_effect = read_float
        self.camera.MV_CC_SetFloatValue.side_effect = set_float
        self.camera.MV_XML_GetNodeAccessMode.side_effect = read_access
        self.camera.MV_CC_GetEnumValue.return_value = 0

    async def test_image_quality_writes_one_node_and_returns_camera_readback_during_acquisition(self):
        session = await self._start_stream(self.gige)
        for parameter, key, value in (("exposure_us", "ExposureTime", 500),
                                      ("gain_db", "Gain", 4.12),
                                      ("frame_rate", "AcquisitionFrameRate", 30)):
            status, body = await camera_request(dict(session, parameter=parameter, value=value), "image-quality")
            self.assertEqual(status, 200)
            self.assertEqual(body["connection_id"], session["connection_id"])
            self.assertAlmostEqual(body[parameter]["value"], round(value, 1), places=5)
            self.camera.MV_CC_SetFloatValue.assert_called_once_with(key, value)
            self.camera.MV_CC_SetFloatValue.reset_mock()
        self.assertTrue(mvs.current_stream().running)
        self.camera.MV_CC_StopGrabbing.assert_not_called()
        self.camera.MV_CC_SetEnumValue.assert_not_called()
        self.camera.MV_CC_SetBoolValue.assert_not_called()
        self.camera.MV_CC_SetCommandValue.assert_not_called()

    async def test_image_quality_rejects_stale_invalid_and_locked_edits_without_writing(self):
        session = await self._connect(self.gige)
        body = dict(session, parameter="exposure_us", value=500)
        stale = dict(body, connection_id="0" * 32)
        self.assertEqual((await camera_request(stale, "image-quality"))[0], 409)
        self.camera.MV_CC_GetFloatValue.assert_not_called()
        for invalid in (dict(body, parameter="TriggerMode"), dict(body, gain_db=3),
                        dict(body, value=True), dict(body, value="200"), dict(body, value=44)):
            self.assertEqual((await camera_request(invalid, "image-quality"))[0], 422)

        def auto_enabled(key, mode):
            mode.nCurValue = camera_types.MV_EXPOSURE_AUTO_MODE_CONTINUOUS
            return 0

        self.camera.MV_CC_GetEnumValue.side_effect = auto_enabled
        self.assertEqual((await camera_request(body, "image-quality"))[0], 409)
        self.camera.MV_XML_GetNodeAccessMode.side_effect = OSError()
        self.assertEqual((await camera_request(dict(body, parameter="gain_db", value=3), "image-quality"))[0], 409)
        self.camera.MV_CC_SetFloatValue.assert_not_called()

    async def test_image_quality_missing_confirmation_is_not_a_success_or_a_second_write(self):
        session = await self._connect(self.gige)

        def lose_readback(key, value):
            self.camera.MV_CC_GetFloatValue.side_effect = OSError()
            return 0

        self.camera.MV_CC_SetFloatValue.side_effect = lose_readback
        status, _ = await camera_request(dict(session, parameter="gain_db", value=12), "image-quality")
        self.assertEqual(status, 503)
        self.camera.MV_CC_SetFloatValue.assert_called_once_with("Gain", 12)

    async def test_image_quality_rejects_missing_wrong_and_expired_sessions_before_reading_nodes(self):
        session = await self._connect(self.gige)
        for query in ({}, dict(session, device_id=" "), dict(session, connection_id="invalid")):
            self.assertEqual((await camera_request(action="image-quality", query=query))[0], 422)
        wrong = dict(session, device_id=self.usb["device_id"])
        self.assertEqual((await camera_request(action="image-quality", query=wrong))[0], 409)
        await camera_request({"device_id": session["device_id"]}, "disconnect-device")
        self.assertEqual((await camera_request(action="image-quality", query=session))[0], 409)
        await self._connect(self.gige)
        self.assertEqual((await camera_request(action="image-quality", query=session))[0], 409)
        self.camera.MV_CC_GetFloatValue.assert_not_called()
        self.camera.MV_CC_GetEnumValue.assert_not_called()

    async def test_auto_exposure_uses_full_mono_frame_and_releases_manual_control(self):
        session = await self._connect(self.gige)
        original_read = self.camera.MV_CC_GetEnumValue.side_effect

        def read_enum(key, node):
            if key == "PixelFormat":
                node.nCurValue = camera_types.PixelType_Gvsp_Mono8
                return 0
            return original_read(key, node) if original_read else 0

        self.camera.MV_CC_GetEnumValue.side_effect = read_enum
        settings = dict(session, enabled=True, target_gray=110)
        status, body = await camera_request(settings, "auto-exposure")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "waiting")
        self.camera.MV_CC_SetFloatValue.assert_not_called()
        edit = dict(session, parameter="exposure_us", value=500)
        self.assertEqual((await camera_request(edit, "image-quality"))[0], 409)

        pixel_buffer = (ctypes.c_ubyte * 4)(40, 120, 120, 40)
        frames = iter(range(1, 11))
        finished = Event()

        def read_frame(frame, timeout):
            number = next(frames, None)
            if number is None:
                finished.set()
                Event().wait(timeout / 1000)
                return sdk_errors.MV_E_NODATA
            frame.pBufAddr = pixel_buffer
            info = frame.stFrameInfo
            info.nWidth, info.nHeight, info.nFrameLen = 2, 2, 4
            info.enPixelType, info.nFrameNum = camera_types.PixelType_Gvsp_Mono8, number
            return 0

        self.camera.MV_CC_GetImageBuffer.side_effect = read_frame
        device = {"device_id": session["device_id"]}
        self.assertEqual((await camera_request(device, "start-stream"))[0], 200)
        self.assertTrue(await asyncio.to_thread(finished.wait, 2))
        self.assertEqual(await camera_request(action="auto-exposure", query=session), (200, {
            **session, "enabled": True, "target_gray": 110, "mean_gray": 80.0, "exposure_us": 220, "status": "adjusting",
        }))
        self.camera.MV_CC_SetFloatValue.assert_called_once_with("ExposureTime", 220)
        save = dict(session, streaming=True, expected_image_quality=QUALITY)
        status, saved = await camera_request(save, "user-set-save")
        self.assertEqual(status, 200)
        self.assertTrue(saved["streaming"])
        self.camera.MV_CC_SetCommandValue.assert_called_once_with("UserSetSave")
        _, restarted = await camera_request(action="auto-exposure", query=session)
        self.assertTrue(restarted["enabled"])
        self.assertEqual(restarted["target_gray"], 110)
        self.assertEqual((await camera_request(device, "stop-stream"))[0], 200)
        _, paused = await camera_request(action="auto-exposure", query=session)
        self.assertEqual(paused, {
            **session, "enabled": True, "target_gray": 110, "mean_gray": None, "exposure_us": None, "status": "waiting",
        })
        status, body = await camera_request(dict(settings, enabled=False), "auto-exposure")
        self.assertEqual(status, 200)
        self.assertEqual(body, {**session, **AUTO_EXPOSURE_OFF})
        self.assertEqual((await camera_request(edit, "image-quality"))[0], 200)

    def test_auto_exposure_lowers_bright_images_holds_target_and_respects_limits(self):
        auto = AutoExposure(enabled=True)
        for mean, exposure, minimum, maximum, expected in (
            (220, 200, 50, 10000, (100, "adjusting")),
            (114, 200, 50, 10000, (200, "stable")),
            (4, 9000, 50, 9000, (9000, "limit")),
            (253, 50, 50, 10000, (50, "limit")),
            (240, 65, 50, 10000, (50, "adjusting")),
        ):
            with self.subTest(mean=mean, exposure=exposure):
                self.assertEqual(auto.next_exposure(mean, exposure, minimum, maximum), expected)

    async def test_auto_exposure_rejects_wrong_format_firmware_conflict_and_stale_session(self):
        session = await self._connect(self.gige)
        payload = dict(session, enabled=True, target_gray=110)
        for changes in ({}, {"enabled": "true"}, {"target_gray": -1}, {"target_gray": 256},
                        {"enabled": None, "target_gray": 110}, {"enabled": True, "target_gray": None}):
            self.assertEqual((await camera_request(dict(session, **changes), "auto-exposure"))[0], 422)
        stale = dict(payload, connection_id="0" * 32)
        self.assertEqual((await camera_request(stale, "auto-exposure"))[0], 409)
        self.camera.MV_CC_GetEnumValue.assert_not_called()

        def read_enum(key, node):
            node.nCurValue = camera_types.PixelType_Gvsp_RGB8_Packed if key == "PixelFormat" else 0
            return 0

        self.camera.MV_CC_GetEnumValue.side_effect = read_enum
        self.assertEqual((await camera_request(payload, "auto-exposure"))[0], 409)
        self.camera.MV_CC_GetEnumValue.side_effect = lambda _key, node: (
            setattr(node, "nCurValue", camera_types.MV_EXPOSURE_AUTO_MODE_CONTINUOUS) or 0
        )
        self.assertEqual((await camera_request(payload, "auto-exposure"))[0], 409)
        self.camera.MV_CC_SetEnumValueByString.assert_not_called()
        self.camera.MV_CC_SetFloatValue.assert_not_called()
        self.camera.MV_CC_SetCommandValue.assert_not_called()

    async def test_auto_exposure_partial_updates_preserve_other_settings_and_off_needs_no_node_reads(self):
        session = await self._connect(self.gige)
        self.camera.MV_CC_GetEnumValue.side_effect = lambda key, node: (
            setattr(node, "nCurValue", camera_types.PixelType_Gvsp_Mono8 if key == "PixelFormat" else 0) or 0
        )
        self.assertEqual(await camera_request(dict(session, enabled=True), "auto-exposure"), (
            200, {**session, **AUTO_EXPOSURE_OFF, "enabled": True, "status": "waiting"},
        ))
        self.camera.MV_CC_GetFloatValue.reset_mock()
        self.camera.MV_CC_GetFloatValue.side_effect = RuntimeError("Unavailable")
        self.camera.MV_CC_GetEnumValue.reset_mock()
        for target in (0, 255):
            with self.subTest(target=target):
                self.assertEqual(await camera_request(dict(session, target_gray=target), "auto-exposure"), (
                    200, {**session, **AUTO_EXPOSURE_OFF, "enabled": True, "target_gray": target, "status": "waiting"},
                ))
        off = dict(session, enabled=False)
        self.assertEqual((await camera_request(dict(off, connection_id="0" * 32), "auto-exposure"))[0], 409)
        self.assertEqual(await camera_request(off, "auto-exposure"), (
            200, {**session, **AUTO_EXPOSURE_OFF, "target_gray": 255},
        ))
        self.camera.MV_CC_GetFloatValue.assert_not_called()
        self.camera.MV_CC_GetEnumValue.assert_not_called()
        self.camera.MV_CC_SetFloatValue.assert_not_called()

    async def test_auto_exposure_changes_are_broadcast_to_open_tabs(self):
        session = await self._connect(self.gige)
        self.camera.MV_CC_GetEnumValue.side_effect = lambda key, node: (
            setattr(node, "nCurValue", camera_types.PixelType_Gvsp_Mono8 if key == "PixelFormat" else 0) or 0
        )
        with patch.object(controller.camera_service._events, "publish_auto_exposure", new_callable=AsyncMock) as publish:
            status, body = await camera_request(dict(session, enabled=True, target_gray=128), "auto-exposure")
        self.assertEqual(status, 200)
        publish.assert_awaited_once()
        self.assertEqual(publish.await_args.args[0].model_dump(), body)

    async def test_auto_exposure_skips_identical_writes_after_camera_rounding(self):
        session = await self._connect(self.gige)
        active = mvs._confirmed_camera(**session)
        active.auto_exposure = AutoExposure(enabled=True)
        self.camera.MV_CC_GetFloatValue.side_effect = lambda _key, node: (
            setattr(node, "fCurValue", 50) or setattr(node, "fMin", 45) or setattr(node, "fMax", 10000) or 0
        )
        self.camera.MV_CC_SetFloatValue.side_effect = None
        self.camera.MV_CC_SetFloatValue.return_value = 0
        worker = Mock()
        worker.submit.side_effect = lambda sample: mvs._adjust_auto_exposure(
            active, camera_types, sample[1], sample[0],
        )
        for cycle, (gray, writes) in enumerate(((104, 1), (104, 1), (104, 1), (100, 2)), 1):
            active.auto_exposure.frames = cycle * SAMPLE_FRAME_INTERVAL - 1
            mvs._submit_auto_exposure_sample(active, worker, Frame(0, 0, 1, 1, "mono8", bytes([gray])))
            self.assertEqual(active.auto_exposure.status, "unchanged")
            self.assertEqual(active.auto_exposure.exposure_us, 50)
            self.assertEqual(self.camera.MV_CC_SetFloatValue.call_count, writes)

    async def test_auto_exposure_worker_does_not_block_frame_publication(self):
        started = Event()
        release = Event()
        processed = []

        def process(frame):
            processed.append(frame.frame_index)
            started.set()
            release.wait(1)

        worker = mvs._AutoExposureWorker(process)
        worker.start()
        worker.submit(Frame(1, 0, 1, 1, "mono8", bytes([1])))
        self.assertTrue(started.wait(1))
        numbers = iter((2, 3))
        finished = Event()

        def read(ready):
            number = next(numbers, None)
            if number is None:
                finished.set()
                Event().wait(0.01)
                return None
            frame = Frame(number, 0, 1, 1, "mono8", bytes([number]))
            worker.submit(frame)
            return frame

        runtime = mvs.StreamRuntime("test", read)
        try:
            runtime.start()
            self.assertTrue(await asyncio.to_thread(finished.wait, 1))
            revision, _ = runtime.wait_next(0)
            self.assertGreaterEqual(revision, 2)
            release.set()
            for _ in range(100):
                if len(processed) == 2:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(processed, [1, 3])
        finally:
            runtime.stop()
            release.set()
            worker.stop()

    async def test_latest_only_acquisition_releases_buffers_and_preserves_connection_on_stop(self):
        request = {"device_id": self.gige["device_id"]}
        self.assertEqual((await camera_request(request, "start-stream"))[0], 409)
        connection = await self._connect(self.gige)
        pixels = (ctypes.c_ubyte * 2)()
        captured = Event()
        frames = iter((101, 102, 103))

        def read(frame, timeout):
            number = next(frames, None)
            if number is None:
                captured.set()
                Event().wait(timeout / 1000)
                return sdk_errors.MV_E_NODATA
            pixels[:] = [number, 7]
            frame.pBufAddr = pixels
            info = frame.stFrameInfo
            info.nWidth, info.nHeight, info.nFrameLen = 2, 1, 2
            info.enPixelType, info.nFrameNum = camera_types.PixelType_Gvsp_Mono8, number
            return 0

        def free(_):
            pixels[:] = [0, 0]
            return 0

        self.camera.MV_CC_GetImageBuffer.side_effect = read
        self.camera.MV_CC_FreeImageBuffer.side_effect = free
        running = dict(connection, connected=True, streaming=True)
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit:
            for _ in range(2):
                self.assertEqual(await camera_request(request, "start-stream"), (200, running))
            self.assertTrue(await asyncio.to_thread(captured.wait, 2))
            self.camera.MV_CC_SetGrabStrategy.assert_called_once_with(camera_types.MV_GrabStrategy_LatestImagesOnly)
            self.camera.MV_CC_StartGrabbing.assert_called_once()
            self.assertEqual(self.camera.MV_CC_FreeImageBuffer.call_count, 3)
            self.assertEqual(await camera_request(action="connection-status"), (200, running))
            stream = await controller.camera_service.current_stream()
            revision, frame = stream.wait_next(0)
            self.assertEqual((revision, frame.frame_index, frame.pixels), (3, 103, bytes([103, 7])))
            for action in ("stop-stream", "disconnect-device"):
                self.assertEqual((await camera_request({"device_id": "other"}, action))[0], 409)
                self.assertTrue(stream.running)
            for _ in range(2):
                self.assertEqual(await camera_request(request, "stop-stream"), (200, dict(running, streaming=False)))
            self.assertIsNone(stream.wait_next(0)[1])
            self.camera.MV_CC_StopGrabbing.assert_called_once()
            self.camera.MV_CC_CloseDevice.assert_not_called()
            self.assertEqual(emit.await_args_list, [
                call("camera-connection", running, to=None),
                call("camera-connection", dict(running, streaming=False), to=None),
            ])

    def test_frame_metrics_prefer_chunks_and_measure_bandwidth_from_received_frames(self):
        # 512 x 244 mono pixels plus 72 bytes of camera metadata.
        pixels = (ctypes.c_ubyte * 125_000)(1, 2)
        nodes = {"ResultingFrameRate": 29.75, "ExposureTime": 3200.5, "Gain": 0}

        def read(frame, timeout):
            frame.pBufAddr = pixels
            info = frame.stFrameInfo
            info.nWidth, info.nHeight, info.nFrameLenEx = 512, 244, len(pixels)
            info.nFrameNum = self.camera.MV_CC_GetImageBuffer.call_count * 10
            info.enPixelType = camera_types.PixelType_Gvsp_Mono8
            info.fExposureTime, info.fGain = chunks
            return 0

        def get_float(key, value):
            self.assertEqual(self.camera.MV_CC_FreeImageBuffer.call_count, self.camera.MV_CC_GetImageBuffer.call_count)
            value.fCurValue = nodes[key]
            return 0

        self.camera.MV_CC_GetImageBuffer.side_effect = read
        self.camera.MV_CC_GetFloatValue.side_effect = get_float
        metrics = mvs._CameraMetrics()
        with patch.object(mvs.time, "monotonic", return_value=1) as clock:
            chunks = (0, 0)
            frame = mvs._read_latest(self.camera, camera_types, metrics)
            self.assertEqual((frame.fps, frame.exposure_us, frame.gain_db, frame.bandwidth_mbps),
                             (29.75, 3200.5, 0, None))
            chunks = (1200, 1.25)
            frame = mvs._read_latest(self.camera, camera_types, metrics)
            self.assertEqual((frame.exposure_us, frame.gain_db), chunks)
            self.assertEqual(self.camera.MV_CC_GetFloatValue.call_count, 3)
            self.assertIsNone(frame.bandwidth_mbps)

            clock.return_value += 1.25
            chunks = (0, 0)
            nodes["ResultingFrameRate"] = float("nan")
            nodes["ExposureTime"] = 500
            frame = mvs._read_latest(self.camera, camera_types, metrics)
            # Two received frames in 1.25 seconds, even though the frame number jumped by 20.
            self.assertEqual((frame.fps, frame.exposure_us, frame.gain_db, frame.bandwidth_mbps),
                             (None, 500, 0, 1.6))
            self.assertEqual(len(frame.pixels), 512 * 244)
            clock.return_value += 1
            self.assertEqual(mvs._read_latest(self.camera, camera_types, metrics).bandwidth_mbps, 1.0)
            self.camera.MV_CC_GetFloatValue.side_effect = None
            self.camera.MV_CC_GetFloatValue.return_value = sdk_errors.MV_E_PARAMETER
            frame = mvs._read_latest(self.camera, camera_types, mvs._CameraMetrics())
            self.assertEqual((frame.fps, frame.exposure_us, frame.gain_db, frame.bandwidth_mbps, frame.pixels),
                             (None, None, None, None, bytes(pixels)[:512 * 244]))

    async def test_stream_stops_before_handle_release_and_ignores_stale_sessions(self):
        request = {"device_id": self.gige["device_id"]}
        for action in ("disconnect", "loss", "shutdown"):
            self.camera.MV_CC_IsDeviceConnected.return_value = True
            await self._start_stream(self.gige)
            session = await controller.camera_service.current_stream()
            self.assertTrue(session.running)
            if action == "loss":
                self.camera.MV_CC_IsDeviceConnected.return_value = False
                self.assertFalse((await controller.camera_service.refresh_connection_status()).streaming)
            elif action == "shutdown":
                controller.camera_service.shutdown()
            else:
                self.assertEqual((await camera_request(request, "disconnect-device"))[0], 200)
            self.assertFalse(session.running)
            self.assertIsNone(await controller.camera_service.current_stream())
            self.assertEqual(self.camera.method_calls[-3:], [
                call.MV_CC_StopGrabbing(), call.MV_CC_CloseDevice(), call.MV_CC_DestroyHandle(),
            ])

    async def test_bad_frame_frees_sdk_buffer_and_failed_start_keeps_handle(self):
        request = {"device_id": self.gige["device_id"]}
        self.assertEqual((await camera_request(self.gige))[0], 200)
        with patch.object(self.camera.MV_CC_StartGrabbing, "return_value", 1):
            self.assertEqual((await camera_request(request, "start-stream"))[0], 503)
        self.assertIsNone(await controller.camera_service.current_stream())
        self.camera.MV_CC_GetImageBuffer.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "Invalid MVS"):
            mvs._read_latest(self.camera, camera_types, mvs._CameraMetrics())
        self.camera.MV_CC_FreeImageBuffer.assert_called_once()
        self.camera.MV_CC_CloseDevice.assert_not_called()

    async def test_failed_stop_publishes_stopped_and_retries_native_cleanup_before_start(self):
        request = {"device_id": self.gige["device_id"]}
        stopped = dict(await self._start_stream(self.gige), connected=True, streaming=False)
        running = dict(stopped, streaming=True)
        session = mvs.current_stream()
        with (
            patch.object(self.camera, "MV_CC_StopGrabbing", return_value=sdk_errors.MV_E_PARAMETER) as failed_stop,
            patch.object(socket_server, "emit", new_callable=AsyncMock) as emit,
            self.assertLogs("uvicorn.hik", level="ERROR"),
        ):
            self.assertEqual((await camera_request(request, "stop-stream"))[0], 503)
            self.assertFalse(session.running)
            self.assertIsNone(mvs._stream)
            self.assertEqual(await camera_request(action="connection-status"), (200, stopped))
            emit.assert_awaited_once_with("camera-connection", stopped, to=None)
            self.assertEqual((await camera_request(request, "start-stream"))[0], 503)
            self.camera.MV_CC_StartGrabbing.assert_called_once()
            self.assertEqual(failed_stop.call_count, 2)
        self.assertEqual(await camera_request(request, "start-stream"), (200, running))
        self.camera.MV_CC_StopGrabbing.assert_called_once()
        self.assertIsNot(mvs.current_stream(), session)
        self.camera.MV_CC_CloseDevice.assert_not_called()

    async def test_first_read_failure_returns_unavailable_and_allows_restart(self):
        request = {"device_id": self.gige["device_id"]}
        stopped = dict(await self._connect(self.gige), connected=True, streaming=False)
        self.camera.MV_CC_GetImageBuffer.return_value = sdk_errors.MV_E_PARAMETER
        with self.assertLogs("uvicorn.hik", level="ERROR"):
            self.assertEqual((await camera_request(request, "start-stream"))[0], 503)
        self.assertIsNone(mvs._stream)
        self.camera.MV_CC_StopGrabbing.assert_called_once()
        self.camera.MV_CC_CloseDevice.assert_not_called()
        self.assertEqual(await camera_request(action="connection-status"), (200, stopped))
        self.camera.MV_CC_GetImageBuffer.side_effect = lambda *_: Event().wait(0.01) or sdk_errors.MV_E_NODATA
        self.assertEqual(await camera_request(request, "start-stream"), (200, dict(stopped, streaming=True)))

    async def test_start_does_not_wait_for_optional_metric_reads(self):
        request = {"device_id": self.gige["device_id"]}
        pixels = (ctypes.c_ubyte * 2)(15, 34)
        reading_fps, release_fps = Event(), Event()

        def read(frame, timeout):
            if self.camera.MV_CC_GetImageBuffer.call_count > 1:
                Event().wait(timeout / 1000)
                return sdk_errors.MV_E_NODATA
            frame.pBufAddr = pixels
            info = frame.stFrameInfo
            info.nFrameLen, info.nWidth, info.nHeight, info.nFrameNum = 2, 2, 1, 1
            info.enPixelType = camera_types.PixelType_Gvsp_Mono8
            return 0

        def get_float(key, value):
            if key == "ResultingFrameRate":
                reading_fps.set()
                if not release_fps.wait(2):
                    raise AssertionError("Start waited for the optional FPS read")
                value.fCurValue = 30
            return 0

        self.camera.MV_CC_GetImageBuffer.side_effect = read
        self.camera.MV_CC_GetFloatValue.side_effect = get_float
        connection = await self._connect(self.gige)
        try:
            self.assertEqual(await camera_request(request, "start-stream"),
                             (200, dict(connection, connected=True, streaming=True)))
            self.assertTrue(await asyncio.to_thread(reading_fps.wait, 1))
            self.camera.MV_CC_FreeImageBuffer.assert_called_once()
        finally:
            release_fps.set()
        revision, frame = await asyncio.to_thread(mvs.current_stream().wait_next, 0)
        self.assertEqual((revision, frame.pixels, frame.fps), (1, bytes(pixels), 30))
        self.assertEqual(await camera_request(request, "stop-stream"),
                         (200, dict(connection, connected=True, streaming=False)))

    async def test_connect_once_using_scan_copy_and_release_on_shutdown(self):
        info = mvs._device_info_by_id[self.gige["device_id"]]
        results = await asyncio.gather(camera_request(self.gige), camera_request(self.gige))
        self.assertRegex(results[0][1]["connection_id"], r"^[0-9a-f]{32}$")
        self.assertEqual(results, [(200, {
            "device_id": self.gige["device_id"], "connected": True,
            "connection_id": results[0][1]["connection_id"],
            "streaming": False, "message": "Camera connected",
        })] * 2)
        self.factory.MV_CC_EnumDevices.assert_called_once()
        self.factory.assert_called_once_with()
        self.assertEqual(self.camera.method_calls, [
            call.MV_CC_CreateHandle(info), call.MV_CC_OpenDevice(camera_types.MV_ACCESS_Exclusive, 0),
            call.MV_CC_IsDeviceConnected(), call.MV_CC_GetIntValueEx("GevSCPSPacketSize", ANY),
            call.MV_CC_GetOptimalPacketSize(), call.MV_CC_IsDeviceConnected(),
        ])
        self.assertEqual((await camera_request(self.usb))[0], 409)
        self.camera.MV_CC_CloseDevice.assert_not_called()
        controller.camera_service.shutdown()
        self.assertEqual(self.factory.mock_calls[-3:], [
            call().MV_CC_CloseDevice(), call().MV_CC_DestroyHandle(), call.MV_CC_Finalize(),
        ])

    async def test_disconnect_releases_once_and_allows_switching_without_rescan(self):
        payload = {"device_id": self.gige["device_id"]}
        self.assertEqual((await camera_request(self.gige))[0], 200)
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit:
            results = await asyncio.gather(
                camera_request(payload, "disconnect-device"), camera_request(payload, "disconnect-device"),
            )
            self.assertEqual(results, [(200, OFFLINE)] * 2)
            self.assertEqual(await camera_request(action="connection-status"), (200, OFFLINE))
            emit.assert_awaited_once_with("camera-connection", OFFLINE, to=None)
        self.assertEqual(self.camera.method_calls[-2:], [call.MV_CC_CloseDevice(), call.MV_CC_DestroyHandle()])
        self.camera.MV_CC_DestroyHandle.assert_called_once()
        self.assertEqual((await camera_request(self.usb))[0], 200)
        self.factory.MV_CC_EnumDevices.assert_called_once()
        self.factory.MV_CC_Finalize.assert_not_called()

    async def test_apply_saves_only_user_set_one_and_keeps_an_idle_camera_idle(self):
        session = await self._connect(self.gige)
        payload = dict(session, streaming=False)
        self.assertEqual(await camera_request(dict(payload, expected_image_quality=QUALITY), "user-set-save"), (200, {
            **payload, "connected": True, "user_set": "UserSet1", "startup_set": True,
        }))
        self.assertEqual(self.camera.method_calls[-3:], [
            call.MV_CC_SetEnumValueByString("UserSetSelector", "UserSet1"),
            call.MV_CC_SetCommandValue("UserSetSave"),
            call.MV_CC_SetEnumValueByString("UserSetDefault", "UserSet1"),
        ])
        self.camera.MV_CC_StartGrabbing.assert_not_called()
        self.camera.MV_CC_StopGrabbing.assert_not_called()
        self.camera.MV_CC_SetFloatValue.assert_not_called()

    async def test_apply_pauses_and_resumes_the_confirmed_stream_before_preview_reconnects(self):
        session = await self._start_stream(self.gige)
        old = mvs.current_stream()
        saving, finish = Event(), Event()

        def save(key):
            self.assertEqual(key, "UserSetSave")
            self.assertFalse(old.running)
            saving.set()
            self.assertTrue(finish.wait(2))
            return 0

        self.camera.MV_CC_SetCommandValue.side_effect = save
        payload = dict(session, streaming=True)
        apply = asyncio.create_task(camera_request(dict(payload, expected_image_quality=QUALITY), "user-set-save"))
        try:
            self.assertTrue(await asyncio.to_thread(saving.wait, 1))
            preview = asyncio.create_task(controller.camera_service.current_stream())
            await asyncio.sleep(0)
            self.assertFalse(preview.done())
        finally:
            finish.set()
        self.assertEqual(await apply, (200, {**payload, "connected": True, "user_set": "UserSet1", "startup_set": True}))
        self.assertIs(await preview, mvs.current_stream())
        self.assertIsNot(mvs.current_stream(), old)
        self.camera.MV_CC_SetCommandValue.assert_called_once_with("UserSetSave")
        self.camera.MV_CC_StopGrabbing.assert_called_once()
        self.assertEqual(self.camera.MV_CC_StartGrabbing.call_count, 2)
        self.camera.MV_CC_CloseDevice.assert_not_called()

    async def test_apply_rejects_unconfirmed_sessions_and_stream_transitions_before_stopping(self):
        session = await self._start_stream(self.gige)
        payload = dict(session, streaming=True, expected_image_quality=QUALITY)
        for invalid in (session, dict(session, streaming=True), dict(payload, user_set="UserSet0"),
                        dict(payload, streaming=1), dict(payload, expected_image_quality={}),
                        dict(payload, expected_image_quality=dict(QUALITY, gain_db=True))):
            self.assertEqual((await camera_request(invalid, "user-set-save"))[0], 422)
        for stale in (dict(payload, connection_id="a" * 32), dict(payload, streaming=False),
                      dict(payload, device_id=self.usb["device_id"])):
            self.assertEqual((await camera_request(stale, "user-set-save"))[0], 409)
        self.camera.MV_CC_StopGrabbing.assert_not_called()
        self.camera.MV_CC_SetEnumValueByString.assert_not_called()
        self.camera.MV_CC_SetCommandValue.assert_not_called()

    async def test_apply_does_not_touch_user_sets_if_acquisition_cannot_stop(self):
        payload = dict(await self._start_stream(self.usb), streaming=True, expected_image_quality=QUALITY)
        with patch.object(self.camera, "MV_CC_StopGrabbing", return_value=1) as stop, self.assertLogs("uvicorn.hik", level="ERROR"):
            self.assertEqual((await camera_request(payload, "user-set-save"))[0], 503)
        self.camera.MV_CC_SetEnumValueByString.assert_not_called()
        self.camera.MV_CC_SetCommandValue.assert_not_called()
        self.camera.MV_CC_StartGrabbing.assert_called_once()
        stop.assert_called_once()

    async def test_apply_rejects_another_tabs_edit_before_stopping_or_saving(self):
        session = await self._start_stream(self.gige)
        edit = dict(session, parameter="exposure_us", value=500)
        self.assertEqual((await camera_request(edit, "image-quality"))[0], 200)
        payload = dict(session, streaming=True, expected_image_quality=QUALITY)
        self.assertEqual((await camera_request(payload, "user-set-save"))[0], 409)
        self.camera.MV_CC_StopGrabbing.assert_not_called()
        self.camera.MV_CC_SetEnumValueByString.assert_not_called()
        self.camera.MV_CC_SetCommandValue.assert_not_called()
        self.assertTrue(mvs.current_stream().running)

    async def test_apply_never_falls_back_to_another_slot_or_retries_a_failed_save(self):
        payload = dict(await self._start_stream(self.gige), streaming=True, expected_image_quality=QUALITY)
        select = self.camera.MV_CC_SetEnumValueByString
        select.return_value = sdk_errors.MV_E_SUPPORT
        with self.assertLogs("uvicorn.hik", level="ERROR"):
            self.assertEqual((await camera_request(payload, "user-set-save"))[0], 503)
        select.assert_called_once_with("UserSetSelector", "UserSet1")
        self.camera.MV_CC_SetCommandValue.assert_not_called()
        self.assertTrue(mvs.current_stream().running)
        select.return_value = 0
        self.camera.MV_CC_SetCommandValue.return_value = sdk_errors.MV_E_PARAMETER
        with self.assertLogs("uvicorn.hik", level="ERROR"):
            self.assertEqual((await camera_request(payload, "user-set-save"))[0], 503)
        self.camera.MV_CC_SetCommandValue.assert_called_once_with("UserSetSave")
        self.assertEqual(select.call_args_list, [call("UserSetSelector", "UserSet1")] * 2)
        self.assertTrue(mvs.current_stream().running)

    async def test_apply_reports_saved_settings_even_if_startup_and_resume_fail(self):
        session = await self._start_stream(self.usb)
        self.camera.MV_CC_SetEnumValueByString.side_effect = [0, sdk_errors.MV_E_SUPPORT]
        self.camera.MV_CC_StartGrabbing.return_value = sdk_errors.MV_E_PARAMETER
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit, self.assertLogs("uvicorn.hik"):
            result = await camera_request(dict(session, streaming=True, expected_image_quality=QUALITY), "user-set-save")
        stopped = dict(session, connected=True, streaming=False)
        self.assertEqual(result, (200, {**stopped, "user_set": "UserSet1", "startup_set": False}))
        emit.assert_awaited_once_with("camera-connection", stopped, to=None)
        self.camera.MV_CC_SetCommandValue.assert_called_once_with("UserSetSave")

    async def test_reboot_only_resets_the_confirmed_camera_once_after_stopping_acquisition(self):
        payload = await self._start_stream(self.gige)
        stream = mvs.current_stream()
        for invalid in (self.gige, {"device_id": payload["device_id"]}, dict(payload, connection_id="bad"),
                        dict(payload, extra=True)):
            self.assertEqual((await camera_request(invalid, "reboot-device"))[0], 422)
        wrong_camera = dict(payload, device_id=self.usb["device_id"])
        self.assertEqual((await camera_request(wrong_camera, "reboot-device"))[0], 409)
        self.assertTrue(stream.running)
        self.camera.MV_CC_SetCommandValue.assert_not_called()

        self.camera.MV_CC_SetCommandValue.return_value = 0
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit:
            self.assertEqual(await camera_request(payload, "reboot-device"), (200, OFFLINE))
            self.assertEqual((await camera_request(payload, "reboot-device"))[0], 409)
            emit.assert_awaited_once_with("camera-connection", OFFLINE, to=None)
        self.assertFalse(stream.running)
        self.assertIsNone(mvs.connection_status().device_id)
        self.camera.MV_CC_SetCommandValue.assert_called_once_with("DeviceReset")
        self.assertEqual(self.camera.method_calls[-4:], [
            call.MV_CC_StopGrabbing(), call.MV_CC_SetCommandValue("DeviceReset"),
            call.MV_CC_CloseDevice(), call.MV_CC_DestroyHandle(),
        ])

    async def test_reboot_rejects_old_session_even_if_disconnect_broadcast_was_lost(self):
        previous = await self._connect(self.gige)
        with patch.object(socket_server, "emit", side_effect=OSError()), self.assertLogs("uvicorn.hik", level="WARNING"):
            self.assertEqual(await camera_request({"device_id": previous["device_id"]}, "disconnect-device"), (200, OFFLINE))
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit:
            current = await self._start_stream(self.gige)
            self.assertNotEqual(previous["connection_id"], current["connection_id"])
            emit.assert_any_await("camera-connection", dict(current, connected=True, streaming=False), to=None)
        self.assertEqual((await camera_request(previous, "reboot-device"))[0], 409)
        self.assertTrue(mvs.current_stream().running)
        self.camera.MV_CC_StopGrabbing.assert_not_called()
        self.camera.MV_CC_SetCommandValue.assert_not_called()

    async def test_reboot_never_sends_reset_if_acquisition_cannot_stop(self):
        payload = await self._start_stream(self.usb)
        with patch.object(self.camera, "MV_CC_StopGrabbing", return_value=1), self.assertLogs("uvicorn.hik", level="ERROR"):
            self.assertEqual((await camera_request(payload, "reboot-device"))[0], 503)
        self.camera.MV_CC_SetCommandValue.assert_not_called()
        self.assertEqual(mvs.connection_status().connection_id, payload["connection_id"])

    async def test_rejected_reset_publishes_stopped_and_keeps_the_live_connection(self):
        payload = await self._start_stream(self.usb)
        self.camera.MV_CC_SetCommandValue.return_value = sdk_errors.MV_E_PARAMETER
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit, self.assertLogs("uvicorn.hik", level="ERROR"):
            self.assertEqual((await camera_request(payload, "reboot-device"))[0], 503)
            emit.assert_awaited_once_with("camera-connection", dict(payload, connected=True, streaming=False), to=None)
        self.assertEqual(mvs.connection_status().connection_id, payload["connection_id"])
        self.camera.MV_CC_DestroyHandle.assert_not_called()

    async def test_accepted_reset_remains_successful_if_camera_drops_during_close(self):
        payload = await self._connect(self.usb)
        self.camera.MV_CC_SetCommandValue.return_value = 0
        self.camera.MV_CC_CloseDevice.return_value = sdk_errors.MV_E_CALLORDER
        with self.assertLogs("uvicorn.hik", level="WARNING"):
            status, body = await camera_request(payload, "reboot-device")
        self.assertEqual(status, 200)
        self.assertFalse(body["connected"])
        self.assertIsNone(mvs.connection_status().device_id)
        self.camera.MV_CC_DestroyHandle.assert_called_once()

    async def test_reset_cleanup_failure_retries_only_destroy_before_a_new_open(self):
        payload = await self._connect(self.usb)
        self.camera.MV_CC_SetCommandValue.return_value = 0
        self.camera.MV_CC_DestroyHandle.side_effect = [1, 1, 0, 0]
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit, self.assertLogs("uvicorn.hik", level="ERROR"):
            status, body = await camera_request(payload, "reboot-device")
            self.assertEqual((status, body["error"]["code"]), (503, "REBOOT_CLEANUP_FAILED"))
            self.assertEqual({key: body[key] for key in OFFLINE}, OFFLINE)
            emit.assert_awaited_once_with("camera-connection", OFFLINE, to=None)
            self.assertEqual((await camera_request(payload, "reboot-device"))[0], 409)
            self.assertEqual((await camera_request(self.usb))[0], 503)
            self.camera.MV_CC_CreateHandle.assert_called_once()
        current = await self._connect(self.usb)
        self.assertNotEqual(current["connection_id"], payload["connection_id"])
        self.camera.MV_CC_SetCommandValue.assert_called_once_with("DeviceReset")
        self.camera.MV_CC_CloseDevice.assert_called_once()
        self.assertEqual(self.camera.MV_CC_DestroyHandle.call_count, 3)

    async def test_disconnect_rejects_invalid_and_stale_requests(self):
        self.assertEqual((await camera_request(self.usb))[0], 200)
        for data in ({}, {"device_id": " "}, {"device_id": "x" * 129}, self.usb):
            self.assertEqual((await camera_request(data, "disconnect-device"))[0], 422)
        stale = {"device_id": self.gige["device_id"]}
        self.assertEqual((await camera_request(stale, "disconnect-device"))[0], 409)
        self.assertEqual(mvs.connection_status().device_id, self.usb["device_id"])
        self.camera.MV_CC_CloseDevice.assert_not_called()
        self.camera.MV_CC_DestroyHandle.assert_not_called()

    async def test_disconnect_reports_sdk_errors_and_retires_the_handle(self):
        for operation in ("MV_CC_CloseDevice", "MV_CC_DestroyHandle"):
            self.assertEqual((await camera_request(self.usb))[0], 200)
            self.camera.reset_mock()
            with (
                self.subTest(operation=operation),
                patch.object(getattr(self.camera, operation), "return_value", 1),
                self.assertLogs("uvicorn.hik", level="ERROR"),
            ):
                payload = {"device_id": self.usb["device_id"]}
                self.assertEqual((await camera_request(payload, "disconnect-device"))[0], 503)
                self.assertEqual(self.camera.method_calls, [call.MV_CC_CloseDevice(), call.MV_CC_DestroyHandle()])
                self.assertIsNone(mvs.connection_status().device_id)

    async def test_disconnect_reports_both_cleanup_errors_without_masking_either(self):
        self.assertEqual((await camera_request(self.usb))[0], 200)
        self.camera.reset_mock()
        with (
            patch.object(self.camera.MV_CC_CloseDevice, "return_value", 1),
            patch.object(self.camera.MV_CC_DestroyHandle, "return_value", 2),
            self.assertLogs("uvicorn.hik", level="ERROR") as logs,
        ):
            status, body = await camera_request(
                {"device_id": self.usb["device_id"]}, "disconnect-device",
            )
        self.assertEqual(status, 503)
        self.assertIn("MV_CC_CloseDevice", logs.output[0])
        self.assertIn("MV_CC_DestroyHandle", logs.output[0])
        self.assertEqual(self.camera.method_calls, [
            call.MV_CC_CloseDevice(), call.MV_CC_DestroyHandle(),
        ])
        self.assertIsNone(mvs._active_camera)
        self.assertEqual(body["error"]["message"], "Camera disconnection failed.")

    async def test_invalid_unknown_and_stale_summaries_never_open(self):
        for data, status in [
            ({"device_id": self.gige["device_id"]}, 422),
            (dict(self.gige, device_id=None), 422),
            (dict(self.gige, device_id="  "), 422),
            (dict(self.gige, id=0), 422),
            (dict(self.gige, device_id="missing"), 404),
            (dict(self.gige, ip="192.0.2.99"), 409),
            (dict(self.gige, manufacturer="changed"), 409),
        ]:
            with self.subTest(data=data):
                self.assertEqual((await camera_request(data))[0], status)
        self.factory.assert_not_called()

    async def test_create_open_and_connection_failures_release_only_acquired_resources(self):
        for operation, result, cleanup in [
            ("MV_CC_CreateHandle", 0x80000000, []),
            ("MV_CC_OpenDevice", 0x80000203, [call.MV_CC_DestroyHandle()]),
            ("MV_CC_IsDeviceConnected", False, [call.MV_CC_CloseDevice(), call.MV_CC_DestroyHandle()]),
        ]:
            self.camera.reset_mock()
            with self.subTest(operation=operation), patch.object(self.camera, operation, return_value=result), \
                    self.assertLogs("uvicorn.hik", level="ERROR") as logs:
                self.assertEqual(await camera_request(self.usb), (503, {
                    "success": False, "error": {"code": "HTTP_503", "message": "Camera connection failed"},
                    "detail": "Camera connection failed",
                    "device_id": self.usb["device_id"], "connected": False, "connection_id": None,
                    "streaming": False, "message": "Camera connection failed",
                }))
                self.assertEqual(len(logs.records), 1)
                self.assertIsNone(logs.records[0].exc_info)
                self.assertIn("POST /api/camera/connect-device | 503", logs.output[0])
                self.assertIn(operation, logs.output[0])
                self.assertIsNone(mvs._active_camera)
                self.assertEqual([c for c in self.camera.method_calls if c[0] in
                                  ("MV_CC_CloseDevice", "MV_CC_DestroyHandle")], cleanup)

    async def test_usb_and_gentl_skip_packet_probe_and_recover_after_link_loss(self):
        self.assertEqual((await camera_request(self.usb))[0], 200)
        self.camera.MV_CC_IsDeviceConnected.side_effect = [False, True]
        self.assertEqual((await camera_request(self.gentl))[0], 200)
        self.camera.MV_CC_CloseDevice.assert_called_once()
        self.camera.MV_CC_DestroyHandle.assert_called_once()
        self.camera.MV_CC_GetOptimalPacketSize.assert_not_called()
        self.camera.MV_CC_GetIntValueEx.assert_not_called()
        self.camera.MV_CC_SetIntValue.assert_not_called()
        self.camera.MV_CC_StartGrabbing.assert_not_called()

    async def test_gige_packet_size_is_temporary_and_never_saved_to_user_set(self):
        self.camera.MV_CC_GetOptimalPacketSize.return_value = 8164
        session = await self._connect(self.gige)
        self.camera.MV_CC_SetIntValue.assert_not_called()
        sizes = []
        self.camera.MV_CC_StartGrabbing.side_effect = lambda: sizes.append(self.packet_size) or 0
        self.camera.MV_CC_SetCommandValue.side_effect = lambda key: sizes.append(self.packet_size) or 0
        await self._start_stream(self.gige)
        payload = dict(session, streaming=True, expected_image_quality=QUALITY)
        self.assertEqual((await camera_request(payload, "user-set-save"))[0], 200)
        self.assertEqual(sizes, [8164, 1500, 8164])
        device = {"device_id": session["device_id"]}
        self.assertEqual((await camera_request(device, "stop-stream"))[0], 200)
        self.assertEqual(self.packet_size, 1500)
        await self._start_stream(self.gige)
        self.assertEqual((await camera_request(device, "disconnect-device"))[0], 200)
        self.assertEqual(self.packet_size, 1500)
        self.camera.MV_CC_GetOptimalPacketSize.assert_called_once()
        self.assertEqual(self.camera.MV_CC_SetIntValue.call_args_list,
                         [call("GevSCPSPacketSize", 8164), call("GevSCPSPacketSize", 1500)] * 3)
        self.assertFalse(list(mvs._PACKET_DIR.iterdir()))

    async def test_gige_reconnect_keeps_unrestored_size_out_of_user_set_after_sdk_shutdown(self):
        self.camera.MV_CC_GetOptimalPacketSize.return_value = 8164
        session = await self._start_stream(self.gige)
        device = {"device_id": session["device_id"]}
        with patch.object(self.camera, "MV_CC_SetIntValue", return_value=1), self.assertLogs("uvicorn.hik"):
            self.assertEqual((await camera_request(device, "disconnect-device"))[0], 503)
        self.assertEqual(self.packet_size, 8164)
        mvs.close_sdk()
        mvs._sdk = camera_types
        await camera_request()
        session = await self._connect(self.gige)
        payload = dict(session, streaming=False, expected_image_quality=QUALITY)
        with patch.object(self.camera, "MV_CC_SetIntValue", return_value=1), self.assertLogs("uvicorn.hik"):
            self.assertEqual((await camera_request(payload, "user-set-save"))[0], 503)
        self.camera.MV_CC_SetCommandValue.assert_not_called()
        self.assertEqual((await camera_request(payload, "user-set-save"))[0], 200)
        self.assertEqual(self.packet_size, 1500)
        self.camera.MV_CC_SetCommandValue.assert_called_once_with("UserSetSave")

    async def test_gige_apply_resumes_after_one_failed_packet_confirmation_without_saving(self):
        self.camera.MV_CC_GetOptimalPacketSize.return_value = 8164
        session = await self._start_stream(self.gige)
        read = self.camera.MV_CC_GetIntValueEx
        normal = read.side_effect

        def fail_once(key, node):
            read.side_effect = normal
            return sdk_errors.MV_E_SUPPORT

        read.side_effect = fail_once
        payload = dict(session, streaming=True, expected_image_quality=QUALITY)
        with self.assertLogs("uvicorn.hik"):
            self.assertEqual((await camera_request(payload, "user-set-save"))[0], 503)
        self.camera.MV_CC_SetCommandValue.assert_not_called()
        self.assertTrue(mvs.connection_status().streaming)
        self.assertEqual(self.packet_size, 8164)
        self.assertEqual(self.camera.MV_CC_StartGrabbing.call_count, 2)

    async def test_gige_packet_size_skips_invalid_probes_and_falls_back_after_a_rejected_write(self):
        device = {"device_id": self.gige["device_id"]}
        for size in (0, sdk_errors.MV_E_SUPPORT, 1500):
            self.camera.MV_CC_GetOptimalPacketSize.return_value = size
            await self._start_stream(self.gige)
            self.assertEqual((await camera_request(device, "disconnect-device"))[0], 200)
        self.camera.MV_CC_SetIntValue.assert_not_called()
        self.camera.MV_CC_GetOptimalPacketSize.return_value = 4096
        self.camera.MV_CC_SetIntValue.side_effect = OSError("Rejected")
        with self.assertLogs("uvicorn.hik", level="WARNING"):
            await self._start_stream(self.gige)
        self.assertEqual(self.packet_size, 1500)
        self.assertEqual((await camera_request(device, "stop-stream"))[0], 200)
        self.camera.MV_CC_SetIntValue.assert_called_once_with("GevSCPSPacketSize", 4096)

    async def test_gige_preserves_original_when_recovery_record_cannot_be_written(self):
        self.camera.MV_CC_GetOptimalPacketSize.return_value = 8164
        with patch.object(Path, "replace", side_effect=PermissionError()), self.assertLogs("uvicorn.hik"):
            await self._start_stream(self.gige)
        self.assertEqual(self.packet_size, 1500)
        self.camera.MV_CC_SetIntValue.assert_not_called()

    async def test_gige_packet_size_restores_after_failed_start_and_blocks_save_on_failed_restore(self):
        self.camera.MV_CC_GetOptimalPacketSize.return_value = 4096
        session = await self._connect(self.gige)
        device = {"device_id": session["device_id"]}
        with patch.object(self.camera, "MV_CC_StartGrabbing", return_value=1), self.assertLogs("uvicorn.hik"):
            self.assertEqual((await camera_request(device, "start-stream"))[0], 503)
        self.assertEqual(self.packet_size, 1500)
        await self._start_stream(self.gige)
        self.assertEqual(self.packet_size, 4096)
        with patch.object(self.camera, "MV_CC_SetIntValue", return_value=0), self.assertLogs("uvicorn.hik"):
            for streaming in (True, False):
                payload = dict(session, streaming=streaming, expected_image_quality=QUALITY)
                self.assertEqual((await camera_request(payload, "user-set-save"))[0], 503)
        self.camera.MV_CC_SetCommandValue.assert_not_called()
        self.assertEqual((await camera_request(device, "stop-stream"))[0], 200)
        self.assertEqual(self.packet_size, 1500)

    async def test_gige_packet_size_restores_even_when_readback_is_lost(self):
        self.camera.MV_CC_GetOptimalPacketSize.return_value = 8164
        session = await self._start_stream(self.gige)
        with patch.object(self.camera, "MV_CC_GetIntValueEx", return_value=sdk_errors.MV_E_SUPPORT), \
                self.assertLogs("uvicorn.hik"):
            payload = dict(session, streaming=True, expected_image_quality=QUALITY)
            self.assertEqual((await camera_request(payload, "user-set-save"))[0], 503)
        self.assertEqual(self.packet_size, 1500)
        self.camera.MV_CC_SetCommandValue.assert_not_called()

    async def test_status_replays_on_join_and_broadcasts_only_changes_without_scanning(self):
        await self._test_status_replays(controller.camera_service)

    async def _test_status_replays(self, service):
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit:
            self.assertEqual(await camera_request(action="connection-status"), (200, OFFLINE))
            self.factory.assert_not_called()
            await service._events.publish_connection(await service.connection_status(), "first-tab")
            emit.assert_awaited_once_with("camera-connection", OFFLINE, to="first-tab")
            online = dict(await self._connect(self.gige), connected=True, streaming=False)
            emit.assert_awaited_with("camera-connection", online, to=None)
            self.assertEqual(await camera_request(action="connection-status"), (200, online))
            await service._events.publish_connection(await service.connection_status(), "new-tab")
            emit.assert_awaited_with("camera-connection", online, to="new-tab")
            self.assertEqual(emit.await_count, 3)
            self.camera.MV_CC_IsDeviceConnected.return_value = False
            await service._events.publish_connection(await service.connection_status())
            emit.assert_awaited_with("camera-connection", OFFLINE, to=None)
            self.assertEqual(await camera_request(action="connection-status"), (200, OFFLINE))
            self.assertEqual(emit.await_count, 4)
            self.camera.MV_CC_CloseDevice.assert_called_once()
            self.camera.MV_CC_DestroyHandle.assert_called_once()
            self.factory.MV_CC_EnumDevices.assert_called_once()
            self.camera.MV_CC_OpenDevice.assert_called_once()

    async def test_connection_monitor_publishes_link_loss_without_scanning(self):
        service = controller.camera_service
        self.assertEqual((await camera_request(self.gige))[0], 200)
        self.camera.MV_CC_IsDeviceConnected.return_value = False
        with patch.object(socket_server, "emit", new_callable=AsyncMock) as emit:
            status = await service.refresh_connection_status()
        self.assertEqual(status.model_dump(), OFFLINE)
        emit.assert_awaited_once_with("camera-connection", OFFLINE, to=None)
        self.camera.MV_CC_CloseDevice.assert_called_once()
        self.camera.MV_CC_DestroyHandle.assert_called_once()
        self.factory.MV_CC_EnumDevices.assert_called_once()


class CameraWebSocketTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_sends_frame_metadata_then_pixels_for_each_pull(self):
        scope = {
            "type": "websocket", "scheme": "ws", "path": "/ws/camera/stream",
            "query_string": b"device_id=cam", "headers": [(b"host", b"localhost"), (b"origin", b"http://localhost")],
        }
        stream = Mock(device_id="cam", epoch=123, running=True)
        stream.wait_next.side_effect = [
            (1, Frame(162, 1700000000000, 2, 1, "mono8", b"\x01\x02", 29.75, 3200.5, 0, 85.75)),
            (1, None),
            (4, Frame(165, 1700000000100, 2, 1, "mono8", b"\x03\x04")),
        ]
        send = AsyncMock()

        async def client():
            yield {"type": "websocket.connect"}
            for count in (1, 3, 4):
                self.assertEqual(send.await_count, count)
                yield {"type": "websocket.receive", "text": "next"}
            yield {"type": "websocket.disconnect", "code": 1000}

        with patch.object(controller.camera_service, "current_stream", return_value=stream):
            await asyncio.wait_for(app(scope, client().__anext__, send), timeout=2)

        accepted, header1, pixels1, waiting, header2, pixels2 = (event.args[0] for event in send.await_args_list)
        self.assertEqual(accepted["type"], "websocket.accept")
        self.assertEqual(stream.wait_next.call_args_list, [call(0), call(1), call(1)])
        common = {"type": "frame", "device_id": "cam", "stream_epoch": 123, "width": 2, "height": 1, "pixel_format": "mono8"}
        self.assertEqual(json.loads(header1["text"]), dict(
            common, frame_index=162, captured_at_unix_ms=1700000000000,
            fps=29.75, exposure_us=3200.5, gain_db=0, bandwidth_mbps=85.75,
        ))
        self.assertEqual(pixels1, {"type": "websocket.send", "bytes": b"\x01\x02"})
        self.assertEqual(json.loads(waiting["text"]), {"type": "waiting"})
        self.assertEqual(json.loads(header2["text"]), dict(
            common, frame_index=165, captured_at_unix_ms=1700000000100,
            fps=None, exposure_us=None, gain_db=None, bandwidth_mbps=None,
        ))
        self.assertEqual(pixels2, {"type": "websocket.send", "bytes": b"\x03\x04"})


class CameraAutoScanTests(unittest.IsolatedAsyncioTestCase):
    async def test_auto_scan_retries_then_stops_before_sdk_shutdown(self):
        loop = asyncio.get_running_loop()
        scanned = asyncio.Event()
        calls = []

        def scan():
            calls.append("scan")
            if len(calls) == 1:
                raise OSError("SDK unavailable")
            loop.call_soon_threadsafe(scanned.set)
            return []

        with (
            patch.object(tasks, "SCAN_INTERVAL_SECONDS", 0.05),
            patch.object(mvs, "enumerate_devices", scan),
            patch.object(mvs, "close_sdk", lambda: calls.append("shutdown")),
            self.assertLogs("uvicorn.hik", level="WARNING"),
        ):
            async with app.router.lifespan_context(app):
                await asyncio.wait_for(scanned.wait(), timeout=2)
        self.assertEqual(calls, ["scan", "scan", "shutdown"])


class CameraApiTests(unittest.IsolatedAsyncioTestCase):
    def test_camera_scan_route(self):
        schema = app.openapi()
        paths = schema["paths"]
        self.assertEqual(paths["/api/camera/scan-devices"]["get"]["operationId"], "scan_camera_devices")
        self.assertEqual(paths["/api/camera/connect-device"]["post"]["operationId"], "connect_camera_device")
        self.assertEqual(paths["/api/camera/disconnect-device"]["post"]["operationId"], "disconnect_camera_device")
        self.assertIn("device_id", schema["components"]["schemas"]["CameraSummary"]["properties"])
        self.assertNotIn("/api/camera", paths)
        self.assertNotIn("/api/cameras", paths)
        route, = [
            route for route in camera_router.routes
            if route.path == "/camera/scan-devices" and "GET" in route.methods
        ]
        self.assertIs(route.endpoint, controller.scan_camera_devices)

    async def test_discovery_groups_interfaces_but_keeps_distinct_cameras(self):
        rows = (camera_types.MV_CC_DEVICE_INFO * 4)()
        for row, mac, serial, model, interface in zip(rows, (1, 1, 2), (b"A", b"A", b"B"),
                (b"First path", b"Nearby path", b"Other camera"), ("10.0.0.1", "192.168.1.8", "192.168.1.8")):
            row.nTLayerType = camera_types.MV_GIGE_DEVICE
            row.nMacAddrHigh = 0x00AB
            row.nMacAddrLow = mac
            data = row.SpecialInfo.stGigEInfo
            data.chSerialNumber[:len(serial)] = serial
            data.chModelName[:len(model)] = model
            data.nCurrentIp = int(IPv4Address("192.168.1.20"))
            data.nCurrentSubNetMask = int(IPv4Address("255.255.255.0"))
            data.nNetExport = int(IPv4Address(interface))
        rows[1].nTLayerType = camera_types.MV_GENTL_GIGE_DEVICE
        gige = rows[1].SpecialInfo.stGigEInfo
        gige.chUserDefinedName[:5] = b"Line1"
        gige.chManufacturerName[:8] = b"Hikrobot"
        gige.chDeviceVersion[:3] = b"1.2"
        gige.nDefultGateWay = int(IPv4Address("192.168.1.1"))
        rows[3].nTLayerType = camera_types.MV_USB_DEVICE
        rows[3].SpecialInfo.stUsb3VInfo.chSerialNumber[:2] = b"S1"
        rows[3].SpecialInfo.stUsb3VInfo.chModelName[:3] = b"USB"
        rows[3].SpecialInfo.stUsb3VInfo.chDeviceVersion[:3] = b"2.3"
        scans = iter((rows, (rows[3], rows[1]), ()))

        def enumerate_devices(mask, devices):
            self.assertEqual(mask, camera_types.MV_GIGE_DEVICE | camera_types.MV_GENTL_GIGE_DEVICE | camera_types.MV_USB_DEVICE)
            current = next(scans)
            devices.nDeviceNum = len(current)
            for i, row in enumerate(current):
                devices.pDeviceInfo[i] = ctypes.pointer(row)
            return 0

        sdk = SimpleNamespace(MvCamera=SimpleNamespace(MV_CC_EnumDevices=enumerate_devices),
                              MV_CC_DEVICE_INFO=camera_types.MV_CC_DEVICE_INFO,
                              MV_CC_DEVICE_INFO_LIST=camera_types.MV_CC_DEVICE_INFO_LIST,
                              MV_GIGE_DEVICE=camera_types.MV_GIGE_DEVICE,
                              MV_GENTL_GIGE_DEVICE=camera_types.MV_GENTL_GIGE_DEVICE,
                              MV_USB_DEVICE=camera_types.MV_USB_DEVICE)
        with patch.object(mvs, "_get_sdk", return_value=sdk):
            near, other, usb = await controller.scan_camera_devices()
            self.assertEqual(asdict(near), {
                "device_id": "GigE:mac:00:AB:00:00:00:01",
                "model": "Nearby path", "serial": "A", "ip": "192.168.1.20", "transport": "GigE",
                "device_user": "Line1", "mac_address": "00:AB:00:00:00:01",
                "subnet_mask": "255.255.255.0", "gateway": "192.168.1.1",
                "manufacturer": "Hikrobot", "version": "1.2", "occupy_user": None,
            })
            self.assertEqual((other.serial, other.ip), ("B", near.ip))
            self.assertNotEqual(near.device_id, other.device_id)
            self.assertEqual(asdict(usb), {
                "device_id": "USB3:serial:S1",
                "model": "USB", "serial": "S1", "ip": None, "transport": "USB3",
                "device_user": None, "mac_address": None, "subnet_mask": None, "gateway": None,
                "manufacturer": None, "version": "2.3", "occupy_user": None,
            })
            gige.nCurrentIp = int(IPv4Address("192.168.1.30"))
            cached = mvs._device_info_by_id[near.device_id].SpecialInfo.stGigEInfo
            self.assertEqual(str(IPv4Address(cached.nCurrentIp)), near.ip)
            self.assertEqual(str(IPv4Address(cached.nNetExport)), "192.168.1.8")
            reordered, moved = await controller.scan_camera_devices()
            self.assertEqual((reordered.device_id, moved.device_id), (usb.device_id, near.device_id))
            self.assertEqual(moved.ip, "192.168.1.30")
            self.assertNotIn(other.device_id, mvs._device_info_by_id)
            self.assertEqual(await controller.scan_camera_devices(), [])
            self.assertEqual(mvs._device_info_by_id, {})

    def test_usb_guid_distinguishes_devices_and_ambiguous_ids_are_not_cached(self):
        rows = (camera_types.MV_CC_DEVICE_INFO * 5)()
        for row, guid, serial in zip(rows, (b"A", b"B", b"", b"", b""), (b"S", b"S", b"S", b"S", b"")):
            row.nTLayerType = camera_types.MV_USB_DEVICE
            data = row.SpecialInfo.stUsb3VInfo
            data.chDeviceGUID[:len(guid)] = guid
            data.chSerialNumber[:len(serial)] = serial

        def enumerate_devices(mask, devices):
            devices.nDeviceNum = len(rows)
            for i, row in enumerate(rows):
                devices.pDeviceInfo[i] = ctypes.pointer(row)
            return 0

        with (
            patch.object(camera_types, "MvCamera", SimpleNamespace(MV_CC_EnumDevices=enumerate_devices), create=True),
            patch.object(mvs, "_get_sdk", return_value=camera_types),
            patch.object(mvs, "_device_info_by_id", {}),
        ):
            ids = [device.device_id for device in mvs.enumerate_devices()]
            self.assertEqual(ids, ["USB3:guid:A", "USB3:guid:B", None, None, None])
            self.assertEqual(set(mvs._device_info_by_id), set(ids[:2]))

    async def test_route_uses_shared_camera_service(self):
        with patch.object(camera_service, "scan_devices", return_value=[]) as scan:
            self.assertEqual(await controller.scan_camera_devices(), [])
            scan.assert_awaited_once_with()

    async def test_sdk_failure_returns_service_unavailable(self):
        with patch.object(mvs, "_get_sdk", side_effect=OSError("Missing bundled runtime")):
            with self.assertLogs("uvicorn.hik", level="ERROR") as logs:
                status, body = await camera_request()
        self.assertEqual(status, 503)
        self.assertEqual(body["error"]["code"], "HTTP_503")
        self.assertIn("Missing bundled runtime", logs.output[0])
        self.assertNotIn("Missing bundled runtime", json.dumps(body))

    async def test_failed_broadcast_keeps_http_result_and_retries_after_a_single_client_replay(self):
        service = CameraService()
        with (
            patch.object(controller, "camera_service", service),
            patch.object(mvs, "enumerate_devices", return_value=[]),
            patch.object(socket_server, "emit", side_effect=[RuntimeError("socket down"), None, None]) as emit,
        ):
            with self.assertLogs("uvicorn.hik", level="WARNING") as logs:
                self.assertEqual(await camera_request(), (200, []))
            self.assertIn("camera-devices", logs.output[0])
            if service.current_devices() is not None:
                await service._events.publish_devices(service.current_devices(), "new-tab")
            self.assertEqual(await camera_request(), (200, []))
            self.assertEqual(await camera_request(), (200, []))
            self.assertEqual(emit.await_args_list, [
                call("camera-devices", [], to=None),
                call("camera-devices", [], to="new-tab"),
                call("camera-devices", [], to=None),
            ])

    async def test_socket_join_replays_latest_list_and_live_status_without_scanning(self):
        with (
            patch.object(mvs, "enumerate_devices", return_value=[]) as scan,
            patch.object(mvs, "connection_status", return_value=CameraConnectionStatus(**OFFLINE)),
            patch.object(socket_server, "emit") as emit,
        ):
            await camera_service.scan_devices()
            emit.reset_mock()
            await socket_server.handlers["/"]["connect"]("new-tab", {})
            scan.assert_called_once()
            self.assertEqual(emit.await_args_list, [
                call("camera-devices", [], to="new-tab"),
                call("camera-connection", OFFLINE, to="new-tab"),
            ])

    async def test_socket_join_replays_auto_exposure_for_the_current_connection(self):
        online = {
            "connected": True, "device_id": "USB3:serial:TEST",
            "connection_id": "a" * 32, "streaming": True,
        }
        auto = AutoExposureStatusResponse(
            device_id=online["device_id"], connection_id=online["connection_id"],
            enabled=True, target_gray=120, mean_gray=118.5, exposure_us=429, status="stable",
        )
        camera_events.reset()
        self.addCleanup(camera_events.reset)
        await camera_events.publish_auto_exposure(auto)
        with (
            patch.object(camera_service, "connection_status", new=AsyncMock(return_value=CameraConnectionStatus(**online))),
            patch.object(camera_service, "current_devices", return_value=None),
            patch.object(socket_server, "emit", new_callable=AsyncMock) as emit,
        ):
            await socket_server.handlers["/"]["connect"]("new-tab", {})
        self.assertEqual(emit.await_args_list, [
            call("camera-connection", online, to=None),
            call("camera-auto-exposure", auto.model_dump(), to="new-tab"),
        ])

    async def test_validation_does_not_echo_request_values(self):
        with self.assertLogs("uvicorn.hik", level="WARNING"):
            status, body = await camera_request({"device_id": {"token": "private-value"}}, "disconnect-device")
        self.assertEqual(status, 422)
        self.assertEqual(body["error"]["code"], "INVALID_REQUEST")
        self.assertEqual(body["detail"][0]["loc"], ["body", "device_id"])
        self.assertNotIn("private-value", json.dumps(body))

    async def test_unexpected_error_is_private_and_reaches_server_logging(self):
        scope = {"type": "http", "method": "GET", "path": "/api/camera/scan-devices",
                 "query_string": b"", "headers": []}
        send = AsyncMock()
        with patch.object(camera_service, "scan_devices", side_effect=TypeError("private detail")):
            with self.assertRaisesRegex(TypeError, "private detail"):
                await app(scope, AsyncMock(), send)
        start, response = [event.args[0] for event in send.await_args_list]
        self.assertEqual(start["status"], 500)
        self.assertEqual(json.loads(response["body"])["error"]["code"], "INTERNAL_ERROR")
        self.assertNotIn(b"private detail", response["body"])

    async def test_unexpected_lookup_error_is_not_reported_as_camera_not_found(self):
        with patch.object(camera_service, "connect_device", side_effect=KeyError("internal_key")):
            with self.assertRaisesRegex(KeyError, "internal_key"):
                await controller.connect_camera_device(
                    ConnectDeviceRequest(
                        device_id="USB3:serial:S1", model="Camera", serial="S1", ip=None,
                        transport="USB3", device_user=None, mac_address=None,
                        subnet_mask=None, gateway=None, manufacturer=None, version=None, occupy_user=None,
                    ),
                )

    async def test_device_list_emits_changes_and_replays_latest_success(self):
        service = CameraService()
        camera = mvs.CameraSummary(
            device_id="USB3:serial:USB1",
            model="Camera", serial="USB1", ip=None, transport="USB3",
            device_user=None, mac_address=None, subnet_mask=None, gateway=None,
            manufacturer=None, version=None, occupy_user=None,
        )
        with (
            patch.object(mvs, "enumerate_devices", side_effect=[[camera], [camera], OSError(), []]),
            patch.object(socket_server, "emit", new_callable=AsyncMock) as emit,
        ):
            if service.current_devices() is not None:
                await service._events.publish_devices(service.current_devices(), "new-client")
            emit.assert_not_awaited()
            await service.scan_devices()
            await service.scan_devices()
            with self.assertRaises(OSError):
                await service.scan_devices()
            emit.assert_awaited_once_with("camera-devices", [asdict(camera)], to=None)
            if service.current_devices() is not None:
                await service._events.publish_devices(service.current_devices(), "new-client")
            emit.assert_awaited_with("camera-devices", [asdict(camera)], to="new-client")
            await service.scan_devices()
            emit.assert_awaited_with("camera-devices", [], to=None)



class _FakeMp4Writer:
    def __init__(self, path, width, height, fps, pixel_format, *, fail_write=False):
        self.path = Path(path)
        self.width = width
        self.height = height
        self.fps = fps
        self.pixel_format = pixel_format
        self.fail_write = fail_write
        self.frames = 0
        self.aborted = False

    def open(self):
        self.path.write_bytes(b"")

    def write(self, pixels):
        if self.fail_write:
            raise RuntimeError("Simulated encoder write error")
        self.frames += 1
        with self.path.open("ab") as handle:
            handle.write(pixels)

    def abort(self):
        self.aborted = True

    def close(self):
        pass


async def _raw_camera_request(method: str, path: str, payload=None):
    scope = {
        "type": "http", "method": method, "query_string": b"",
        "path": "/api/camera/" + path,
        "headers": [(b"content-type", b"application/json")],
    }
    body_bytes = b"" if payload is None else json.dumps(payload).encode()
    receive = AsyncMock(return_value={"type": "http.request", "body": body_bytes})
    send = AsyncMock()
    await app(scope, receive, send)
    messages = [event.args[0] for event in send.await_args_list]
    status = messages[0]["status"]
    content = b"".join(msg.get("body", b"") for msg in messages[1:])
    return status, content


class CameraRecordingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = TemporaryDirectory()
        self.files = RecordingFileManager(Path(self.temp_dir.name))
        self.session = {"device_id": "GigE:mac:02:AB:CD:EF:00:01", "connection_id": "a" * 32}
        self.live_status = CameraConnectionStatus(
            connected=True, device_id=self.session["device_id"],
            connection_id=self.session["connection_id"], streaming=True,
        )
        self.frame_event = Event()
        self.frames_to_emit = [Frame(1, 1700000000000, 16, 16, "mono8", bytes(256), fps=30.0)]
        self.service = CameraService(
            camera_events, recording_files=self.files, writer_factory=_FakeMp4Writer,
        )
        self.service_patch = patch.object(controller, "camera_service", self.service)
        self.service_patch.start()
        camera_events.reset()

    async def asyncTearDown(self):
        self.service.shutdown()
        self.service_patch.stop()
        self.temp_dir.cleanup()

    def _make_stream(self):
        queue = list(self.frames_to_emit)
        sent_first = Event()

        def read(ready):
            if queue:
                frame = queue.pop(0)
                sent_first.set()
                return frame
            self.frame_event.wait(timeout=0.05)
            self.frame_event.clear()
            return queue.pop(0) if queue else None

        stream = StreamRuntime(self.session["device_id"], read)
        stream.start()
        sent_first.wait(timeout=1.0)
        return stream, queue

    async def test_recording_lifecycle_download_deletes_file_immediately(self):
        stream, queue = self._make_stream()
        try:
            with (
                patch.object(mvs, "connection_status", return_value=self.live_status),
                patch.object(mvs, "current_stream", return_value=stream),
                patch.object(socket_server, "emit", new_callable=AsyncMock) as emit,
            ):
                code, started = await camera_request(self.session, "start-recording")
                self.assertEqual(code, 200)
                self.assertEqual(started["state"], "recording")
                self.assertTrue(started["recording"])
                emit.assert_awaited_with("camera-recording", started, to=None)

                # Reboot and UserSet1 save are blocked with 409 while recording is active.
                self.assertEqual((await camera_request(self.session, "reboot-device"))[0], 409)
                save_payload = dict(self.session, streaming=True, expected_image_quality=QUALITY)
                self.assertEqual((await camera_request(save_payload, "user-set-save"))[0], 409)

                # Push frames to the active stream and stop recording.
                for idx in range(2, 5):
                    queue.append(Frame(idx, 1700000000000 + idx * 40, 16, 16, "mono8", bytes([idx]) * 256, fps=30.0))
                    self.frame_event.set()
                    await asyncio.sleep(0.04)

                code, stopped = await camera_request(self.session, "stop-recording")
                self.assertEqual(code, 200)
                self.assertEqual(stopped["state"], "ready")
                self.assertFalse(stopped["recording"])
                self.assertGreaterEqual(stopped["encoded_frames"], 1)
                recording_id = stopped["recording_id"]
                self.assertIsNotNone(recording_id)
                temp_path = Path(self.temp_dir.name) / f"{recording_id}.mp4"
                self.assertTrue(temp_path.is_file())

                # One-time download streams the file and deletes it immediately afterwards.
                dl_status, dl_body = await _raw_camera_request("GET", f"recording-files/{recording_id}")
                self.assertEqual(dl_status, 200)
                self.assertGreater(len(dl_body), 0)
                self.assertFalse(temp_path.exists())

                # A second download or status check sees no leftover file.
                dl_again, _ = await _raw_camera_request("GET", f"recording-files/{recording_id}")
                self.assertEqual(dl_again, 404)
                status_code, status_body = await camera_request(action="recording")
                self.assertEqual(status_code, 200)
                self.assertEqual(status_body["state"], "idle")
        finally:
            stream.stop()

    async def test_discard_and_auto_stop_on_stop_stream(self):
        stream, queue = self._make_stream()
        try:
            with (
                patch.object(mvs, "connection_status", return_value=self.live_status),
                patch.object(mvs, "current_stream", return_value=stream),
                patch.object(mvs, "set_streaming", return_value=CameraConnectionStatus(
                    connected=True, device_id=self.session["device_id"],
                    connection_id=self.session["connection_id"], streaming=False,
                )),
                patch.object(socket_server, "emit", new_callable=AsyncMock),
            ):
                self.assertEqual((await camera_request(self.session, "start-recording"))[0], 200)
                queue.append(Frame(2, 1700000000040, 16, 16, "mono8", b"\x05" * 256, fps=30.0))
                self.frame_event.set()
                await asyncio.sleep(0.05)

                # Stopping acquisition automatically finalizes the recording first.
                code, _ = await camera_request({"device_id": self.session["device_id"]}, "stop-stream")
                self.assertEqual(code, 200)
                _, rec = await camera_request(action="recording")
                self.assertEqual(rec["state"], "ready")
                temp_path = Path(self.temp_dir.name) / f"{rec['recording_id']}.mp4"
                self.assertTrue(temp_path.is_file())

                # Discarding deletes the temporary file immediately.
                del_status, del_body = await _raw_camera_request("DELETE", f"recording-files/{rec['recording_id']}")
                self.assertEqual(del_status, 200)
                self.assertTrue(json.loads(del_body)["discarded"])
                self.assertFalse(temp_path.exists())
        finally:
            stream.stop()

    def test_recorder_handles_zero_frames_low_disk_and_format_change(self):
        base = Path(self.temp_dir.name)

        def low_disk(_path):
            return SimpleNamespace(free=1024)

        rec_low = VideoRecorder(
            device_id="cam", connection_id="b" * 32, path=base / "low.mp4", filename="low.mp4",
            width=16, height=16, pixel_format="mono8", fps=30.0,
            writer_factory=_FakeMp4Writer, disk_usage_fn=low_disk,
        )
        with self.assertRaises(OSError):
            rec_low.start()

        # Zero frames deletes the empty file and reports an error.
        rec_empty = VideoRecorder(
            device_id="cam", connection_id="b" * 32, path=base / "empty.mp4", filename="empty.mp4",
            width=16, height=16, pixel_format="mono8", fps=30.0, writer_factory=_FakeMp4Writer,
        )
        rec_empty.start()
        empty_result = rec_empty.stop()
        self.assertIsNotNone(empty_result.error)
        self.assertIsNone(empty_result.size_bytes)
        self.assertFalse((base / "empty.mp4").exists())

        # Format change mid-recording stops cleanly with an error.
        rec_fmt = VideoRecorder(
            device_id="cam", connection_id="b" * 32, path=base / "fmt.mp4", filename="fmt.mp4",
            width=16, height=16, pixel_format="mono8", fps=30.0, writer_factory=_FakeMp4Writer,
        )
        rec_fmt.start()
        self.assertTrue(rec_fmt.enqueue(Frame(1, 1000, 16, 16, "mono8", b"\x01" * 256), captured_at=1.0))
        self.assertFalse(rec_fmt.enqueue(Frame(2, 1040, 32, 16, "mono8", b"\x01" * 512), captured_at=1.04))
        fmt_result = rec_fmt.stop()
        self.assertIn("changed", fmt_result.error or "")

    def test_ffmpeg_mp4_real_encode_when_available(self):
        try:
            find_ffmpeg()
        except RuntimeError:
            self.skipTest("FFmpeg is not installed on this machine")
        output = Path(self.temp_dir.name) / "real.mp4"
        recorder = VideoRecorder(
            device_id="cam", connection_id="c" * 32, path=output, filename="real.mp4",
            width=32, height=32, pixel_format="mono8", fps=30.0,
        )
        recorder.start()
        for i in range(4):
            recorder.enqueue(
                Frame(i, 1000 + i * 34, 32, 32, "mono8", bytes([i * 40]) * (32 * 32)),
                captured_at=10.0 + i * 0.034,
            )
        result = recorder.stop()
        self.assertIsNone(result.error)
        self.assertGreaterEqual(result.encoded_frames, 4)
        self.assertTrue(output.is_file())
        header = output.read_bytes()[:16]
        self.assertIn(b"ftyp", header)
