# Camera API

The camera route group is mounted at `/api/camera`. Child paths and Socket.IO event names use kebab-case. The Python handler and Swagger operation ID share the same snake_case name.

Use snake_case for Python modules, functions, variables and payload fields. Use PascalCase for classes, with `Error` for exceptions and `Request` or `Response` for operation-specific schemas. Shared models such as `CameraConnectionStatus` describe their data. Use UPPER_SNAKE_CASE for constants and include units such as `SCAN_INTERVAL_SECONDS`.

```text
cameras/
├── router.py      # Đăng ký đường dẫn và hàm xử lý
├── controller.py  # Xử lý yêu cầu và lỗi HTTP cho nhóm camera
├── schemas.py     # Dữ liệu request/response của camera
├── service.py     # Điều phối SDK, giữ kết quả quét mới nhất
├── errors.py      # Lỗi nghiệp vụ camera
├── events.py      # Phát thay đổi và gửi trạng thái cho client mới
├── tasks.py       # Quét nền mỗi 30 giây và kiểm tra kết nối mỗi giây
├── mvs.py         # Giao tiếp với Hikrobot MVS SDK
├── stream_runtime.py # Đọc liên tục và thay thế frame mới nhất
└── test_camera.py # Kiểm tra API, service và SDK giả lập
```

`backend/socket.py` sở hữu máy chủ Socket.IO dùng chung. `events.py` là adapter
của camera cho máy chủ đó. `service.py` chỉ gọi adapter đã được tiêm vào và không
đăng ký route hoặc sự kiện Socket.IO.

| Method | Full path | Handler and operation ID | Status |
| --- | --- | --- | --- |
| GET | `/api/camera/scan-devices` | `scan_camera_devices` | Available |
| GET | `/api/camera/connection-status` | `get_camera_connection_status` | Available |
| POST | `/api/camera/connect-device` | `connect_camera_device` | Available |
| POST | `/api/camera/disconnect-device` | `disconnect_camera_device` | Available |
| POST | `/api/camera/reboot-device` | `reboot_camera_device` | Available |
| POST | `/api/camera/start-stream` | `start_camera_stream` | Available |
| POST | `/api/camera/stop-stream` | `stop_camera_stream` | Available |

GET `/api/camera/scan-devices` and Socket.IO `camera-devices` return the same `device_id` for each camera. GigE uses `GigE:mac:<MAC>`, USB3 uses `USB3:guid:<GUID>`, and either can fall back to `<transport>:serial:<serial>`. Missing or ambiguous IDs are `null`. The backend keeps a copy of the SDK device information for each unique ID from the last successful scan.

`backend/socket.py` owns the shared Socket.IO server mounted at `/socket.io`. Camera events use the latest successful scan for new clients. Before the first successful scan, only the connection status is sent. An empty scan sends `[]`. If a broadcast raises an error, the scan still returns HTTP 200 and the next scan retries the broadcast. Sending the list to one new client does not count as a broadcast.

## Connect device

POST one complete object from the latest scan to `/api/camera/connect-device`. Include all 12 fields, even those with null values. The `device_id` must be a non-empty string. Omit the local Pinia fields `rowIndex` and `selectionKey`.

The backend checks the submitted fields against the last successful scan and opens the cached SDK device without scanning again. Direct GigE cameras report the optimal packet size to the log. Connect does not change the packet size or start acquisition.

| HTTP | Result |
| --- | --- |
| 200 | `{"connected":true,"streaming":false,"device_id":"GigE:mac:02:AB:CD:EF:00:01","connection_id":"e9273b11aa5b4a90becb16b752442bac","message":"Camera connected"}` |
| 404 | The device is absent from the scan. See `detail`. |
| 409 | The submitted data changed or another camera is connected. See `detail`. |
| 422 | The request failed schema validation. See `detail`. |
| 503 | MVS failed to connect. The response includes the requested `device_id`, `connected: false`, `streaming: false` and a message. |

The backend holds one camera open. Each new open gets a unique `connection_id` (32 lowercase hexadecimal characters). A repeated Connect reuses the live handle and ID. Starting or stopping acquisition keeps the ID. Shutdown releases the handle before finalizing MVS.

## Disconnect device

POST only `{"device_id":"GigE:mac:02:AB:CD:EF:00:01"}` to `/api/camera/disconnect-device`. Use the ID of the connected camera. The backend closes the device and destroys its handle while keeping MVS initialized and the scan results available. It publishes the new status through the existing `camera-connection` event when the state changes.

| HTTP | Result |
| --- | --- |
| 200 | `{"connected":false,"device_id":null,"connection_id":null,"streaming":false}`, including repeated requests while disconnected. |
| 409 | A different camera is connected. Its handle stays open. |
| 422 | The ID is missing, blank or longer than 128 characters, or the request includes extra fields. |
| 503 | MVS failed to close the device or destroy the handle. |

## Reboot device

POST `{"device_id":"GigE:mac:02:AB:CD:EF:00:01","connection_id":"e9273b11aa5b4a90becb16b752442bac"}` to `/api/camera/reboot-device`. Capture both IDs when opening the confirmation dialog. Before stopping acquisition, the backend checks both IDs under the SDK lock. A closed or replaced connection returns 409, even for the same device. Missing or malformed IDs return 422.

The backend sends `DeviceReset` once after acquisition stops. HTTP 200 confirms command acceptance and handle release. The camera can drop the link during CloseDevice and may still be restarting. Reconnect manually when it is ready.

If acquisition cannot stop or the command fails, HTTP 503 means the reboot is unconfirmed. The backend publishes the current connection state. If the command succeeds but DestroyHandle fails, HTTP 503 includes `error.code = REBOOT_CLEANUP_FAILED` and the disconnected status. The backend retries only DestroyHandle before opening another handle or at shutdown. Never repeat a reboot to resolve this error.

## Connection status

`GET /api/camera/connection-status` reads the active MVS handle. Socket.IO sends the same `camera-connection` object when a client joins or reconnects, and broadcasts changes to all clients. A successful Connect publishes immediately. The backend checks for link loss every second using `MV_CC_IsDeviceConnected()`. This check never scans or opens a camera.

| State | Payload |
| --- | --- |
| Connected | `{"connected":true,"device_id":"GigE:mac:02:AB:CD:EF:00:01","connection_id":"e9273b11aa5b4a90becb16b752442bac","streaming":false}` |
| Streaming | `{"connected":true,"device_id":"GigE:mac:02:AB:CD:EF:00:01","connection_id":"e9273b11aa5b4a90becb16b752442bac","streaming":true}` |
| Disconnected | `{"connected":false,"device_id":null,"connection_id":null,"streaming":false}` |

## Live stream

Gửi `{"device_id":"GigE:mac:02:AB:CD:EF:00:01"}` tới `POST /api/camera/start-stream` hoặc `POST /api/camera/stop-stream`. Cả hai trả về trạng thái kết nối ở trên. ID khác camera đang mở hoặc chưa kết nối trả 409. Stop giữ kết nối. Khi ngắt camera, backend dừng luồng đọc trước khi đóng và hủy handle.

Start chờ lần đọc ảnh đầu tiên. Nếu có ảnh, backend xác nhận Start sau khi sao chép ảnh và trả buffer cho SDK, trước khi đọc các thông số tùy chọn. Frame đầu tiên được gửi kèm thông số sau khi đọc xong. SDK chưa có ảnh vẫn là kết quả hợp lệ. Nếu lần đọc ảnh đầu lỗi hoặc quá hạn, Start trả 503. Khi luồng đọc đã dừng, `streaming` chuyển về `false` kể cả khi SDK báo lỗi Stop (503). Backend phải dừng được phiên thu của SDK trước khi cho phép Start lần nữa.

MVS dùng `MV_GrabStrategy_LatestImagesOnly`. Nếu luồng đọc chậm, SDK có thể bỏ qua ảnh cũ. Luồng đọc sao chép pixel hợp lệ, trả buffer cho SDK bằng `MV_CC_FreeImageBuffer()` rồi thay thế frame trong một ô nhớ dùng chung. Không ghi đĩa hay lưu lịch sử. Mỗi client chỉ giữ thêm tham chiếu tới frame đang gửi.

WebSocket cùng nguồn `/ws/camera/stream?device_id=<ID đã mã hóa URL>` phục vụ một phiên. Client gửi `next` để nhận frame mới nhất chưa gửi cho client đó. Nếu chờ hết 1 giây mà chưa có frame mới, server trả `{"type":"waiting"}`. Khi có ảnh, server gửi hai tin liên tiếp.

1. JSON có `type="frame"`, `device_id`, `stream_epoch`, `captured_at_unix_ms` (thời điểm backend nhận ảnh), `width`, `height` và `pixel_format`. MVS gửi thêm `frame_index` là số nguyên không âm, có thể nhảy từ 162 lên 165. Nếu trường này thiếu hoặc bằng `null`, FE vẫn vẽ ảnh và hiển thị `FRAME --`.
2. Pixel nhị phân theo hàng từ trên xuống, mỗi pixel có 1 byte với `mono8` hoặc 3 byte với `rgb8` và `bgr8`.

Metadata của mỗi ảnh còn có bốn trường tùy chọn. Backend đọc các node MVS khi có ảnh đầu tiên rồi tối đa một lần mỗi giây trong phiên. Trường thiếu hoặc lỗi có giá trị `null`, hiển thị `--` và không làm gián đoạn ảnh.

| Trường | Nguồn dữ liệu |
| --- | --- |
| `fps` | `ResultingFrameRate` là tốc độ tối đa theo cấu hình hiện tại. Tần số trigger có thể thấp hơn. |
| `exposure_us` | `fExposureTime` của ảnh nếu có, nếu thiếu thì đọc `ExposureTime` (µs). |
| `gain_db` | `fGain` của ảnh nếu có. MVS cũng điền 0 khi thiếu dữ liệu nên dùng node `Gain` để xác nhận cả giá trị 0 dB. |
| `bandwidth_mbps` | Số byte của ảnh gốc (`nFrameLenEx` hoặc `nFrameLen`) × số ảnh thu được mỗi giây × 8 / 1.000.000. FE hiển thị một chữ số thập phân, đơn vị Mbps. |

Mỗi phiên thu bắt đầu đo từ ảnh hợp lệ đầu tiên. Sau ít nhất một giây, backend chia số ảnh hợp lệ nhận thêm cho thời gian thực tế đã trôi qua và bắt đầu khoảng đo mới. Trong lúc chờ kết quả đầu tiên, BW là `null`. Tốc độ đo này chỉ dùng cho BW. Ô FPS vẫn hiển thị `ResultingFrameRate` do camera trả về.

## Kiểm tra

Từ thư mục gốc, chạy bộ kiểm tra camera bằng SDK giả lập. Bộ kiểm tra không mở camera thật và không cần chạy Uvicorn.

```powershell
.\.venv\Scripts\python.exe -m unittest backend.features.cameras.test_camera
```

Khi thay đổi payload hoặc trạng thái Socket.IO, chạy thêm `npm --prefix frontend test` để kiểm tra quy tắc xác thực và đồng bộ của FE.
