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
| GET | `/api/camera/image-quality` | `get_camera_image_quality` | Available |
| POST | `/api/camera/image-quality` | `update_camera_image_quality` | Available |
| GET | `/api/camera/auto-exposure` | `get_camera_auto_exposure` | Available |
| POST | `/api/camera/auto-exposure` | `set_camera_auto_exposure` | Available |
| POST | `/api/camera/user-set-save` | `save_camera_user_set` | Available |
| POST | `/api/camera/connect-device` | `connect_camera_device` | Available |
| POST | `/api/camera/disconnect-device` | `disconnect_camera_device` | Available |
| POST | `/api/camera/reboot-device` | `reboot_camera_device` | Available |
| POST | `/api/camera/start-stream` | `start_camera_stream` | Available |
| POST | `/api/camera/stop-stream` | `stop_camera_stream` | Available |
| GET | `/api/camera/recording` | `get_camera_recording` | Available |
| POST | `/api/camera/start-recording` | `start_camera_recording` | Available |
| POST | `/api/camera/stop-recording` | `stop_camera_recording` | Available |
| GET | `/api/camera/recording-files/{recording_id}` | `download_camera_recording` | Available |
| DELETE | `/api/camera/recording-files/{recording_id}` | `discard_camera_recording` | Available |

GET `/api/camera/scan-devices` and Socket.IO `camera-devices` return the same `device_id` for each camera. GigE uses `GigE:mac:<MAC>`, USB3 uses `USB3:guid:<GUID>`, and either can fall back to `<transport>:serial:<serial>`. Missing or ambiguous IDs are `null`. The backend keeps a copy of the SDK device information for each unique ID from the last successful scan.

`backend/socket.py` owns the shared Socket.IO server mounted at `/socket.io`. Camera events use the latest successful scan for new clients. Before the first successful scan, only the connection status is sent. An empty scan sends `[]`. If a broadcast raises an error, the scan still returns HTTP 200 and the next scan retries the broadcast. Sending the list to one new client does not count as a broadcast.

## Connect device

POST one complete object from the latest scan to `/api/camera/connect-device`. Include all 12 fields, even those with null values. The `device_id` must be a non-empty string. Omit the local Pinia fields `rowIndex` and `selectionKey`.

The backend checks the submitted fields against the last successful scan and opens the cached SDK device without scanning again. For direct GigE, Connect reads `GevSCPSPacketSize` and probes `MV_CC_GetOptimalPacketSize()` once per connection. It does not change the packet size or start acquisition. USB3 and GenTL skip this probe.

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

When a tab changes App Auto Exposure, the backend broadcasts the confirmed
session-bound result through `camera-auto-exposure`. Other tabs apply it only
when both `device_id` and `connection_id` still match their active session.
The latest status is replayed to a newly joined tab when it belongs to the
current connection.
Mean Gray updates continue to use each tab's existing one-second status read.

## Image Quality

`GET /api/camera/image-quality?device_id=<ID đã mã hóa URL>&connection_id=<ID phiên>` đọc một lần từ camera đang mở. Lấy cả hai ID từ cùng một trạng thái kết nối. Có thể đọc trước hoặc trong khi stream. Yêu cầu không quét, mở lại camera, đổi cấu hình hay điều khiển thu ảnh.

HTTP 200 trả về `device_id`, `connection_id`, `auto_exposure`, `app_auto_exposure` và ba trường bên dưới. Client chỉ nhận kết quả nếu cả hai ID vẫn khớp. Phản hồi có `Cache-Control: no-store`.

| Trường | Node MVS | Đơn vị |
| --- | --- | --- |
| `exposure_us` | `ExposureTime` | µs |
| `gain_db` | `Gain` | dB |
| `frame_rate` | `AcquisitionFrameRate` | fps cài đặt, độc lập với `ResultingFrameRate` trên header |

Mỗi trường có `value`, `min`, `max` lấy nguyên từ `MV_CC_GetFloatValue`. `step` là `null` vì `MVCC_FLOATVALUE` không cung cấp bước tăng. `writable` chỉ đúng khi `MV_XML_GetNodeAccessMode` trả về `AM_RW`. Khi không xác nhận được quyền ghi, client vẫn có thể hiển thị số ở chế độ chỉ đọc. `auto_exposure` phản ánh `ExposureAuto` của camera, bằng `null` nếu không đọc được. Khi tự động phơi sáng đang bật, khóa ô Exposure.

Nếu một trường lỗi hoặc nằm ngoài giới hạn, trường đó là `null` và các trường còn lại vẫn sử dụng được. HTTP 503 khi không đọc được cả ba trường hoặc SDK gặp lỗi kết nối. HTTP 409 khi camera chưa kết nối hoặc phiên đã thay đổi. HTTP 422 khi thiếu ID hoặc ID sai định dạng.

`POST /api/camera/image-quality` ghi một thông số cho phiên đang mở. Ví dụ với Exposure 500 µs

```json
{"device_id":"GigE:mac:02:AB:CD:EF:00:01","connection_id":"e9273b11aa5b4a90becb16b752442bac","parameter":"exposure_us","value":500}
```

`parameter` nhận một trong ba tên trường ở bảng trên. Backend kiểm tra lại phiên, quyền ghi và giới hạn trước khi gọi `MV_CC_SetFloatValue`. Nếu giá trị đã khớp thì bỏ qua thao tác ghi. Không tự đổi chế độ tự động, bật/tắt thu ảnh hoặc lưu UserSet. HTTP 200 trả cùng cấu trúc với GET sau khi đọc lại camera.

HTTP 409 khi phiên hết hiệu lực, thông số chỉ đọc hoặc Exposure đang tự động. HTTP 422 khi dữ liệu sai hoặc vượt giới hạn. HTTP 503 khi SDK lỗi hoặc không đọc lại được thông số vừa ghi. Nếu mất phản hồi, dùng GET để xác minh trước khi quyết định ghi lại.

## Auto Exposure

`POST /api/camera/auto-exposure` nhận `device_id`, `connection_id` và ít nhất một trường trong `enabled` (Boolean), `target_gray` (số nguyên từ 0 đến 255). Trường bỏ qua giữ giá trị hiện tại trên backend. Trả về cùng cấu trúc với GET Auto Exposure. Cấu hình thuộc phiên mở camera, mặc định tắt với mục tiêu 110. HTTP 409 nếu phiên đã đổi hoặc không thể bật vì camera không ở Mono8, `ExposureAuto` chưa xác nhận Off hoặc `ExposureTime` không ghi được. Tắt hoặc chỉ đổi mục tiêu không cần đọc Image Quality. Lệnh cấu hình không chuyển chế độ tự phơi sáng của firmware.

`GET /api/camera/auto-exposure` nhận hai ID qua query như Image Quality. Trả về hai ID cùng `enabled`, `target_gray`, `mean_gray`, `exposure_us` và `status`. Image Quality trả cùng dữ liệu trạng thái trong `app_auto_exposure`, bên cạnh `auto_exposure` của firmware. `mean_gray` và `exposure_us` là kết quả đo và đọc lại gần nhất của vòng điều chỉnh, có thể bằng `null` khi chưa có mẫu. Trang Stream đọc trạng thái này mỗi giây khi thu ảnh.

Backend đo trung bình tất cả pixel từ mỗi frame Mono8 thứ 10. Thao tác đo diễn ra sau khi trả buffer cho SDK. Exposure được điều chỉnh về phía mục tiêu trong dung sai ±5 mức xám và trong khoảng giao giữa 50–10.000 µs với giới hạn SDK. Trạng thái `unchanged` cho biết bước điều chỉnh không làm thay đổi thời gian phơi sáng. Vòng điều khiển bỏ qua lệnh ghi trùng giá trị đã xác nhận không đổi. Khi SDK lỗi trong lúc điều chỉnh, vòng điều khiển tắt và trả trạng thái `error`, stream tiếp tục. **Stop** xóa mẫu đang hiển thị và giữ cấu hình cho lần **Start** trong cùng phiên. Ngắt camera xóa cấu hình phiên.

## Apply và UserSet1

Sau khi người dùng xác nhận ghi đè, gửi `POST /api/camera/user-set-save` với phiên, trạng thái thu ảnh và các giá trị SDK đã xác nhận lúc mở hộp thoại. Trường `expected_image_quality` bắt buộc có đủ ba khóa. Dùng `null` cho thông số không đọc được và giữ số gốc trước khi làm tròn.

```json
{
  "device_id": "GigE:mac:02:AB:CD:EF:00:01",
  "connection_id": "e9273b11aa5b4a90becb16b752442bac",
  "streaming": true,
  "expected_image_quality": {"exposure_us": 500, "gain_db": 23.981199264526367, "frame_rate": 60}
}
```

Backend đọc lại thông số dưới cùng khóa SDK với thao tác lưu. Nếu giá trị đã thay đổi, backend trả 409 trước khi dừng thu ảnh hoặc ghi UserSet. Bỏ qua biến động Exposure khi firmware tự động phơi sáng hoặc ứng dụng đang tự chỉnh Exposure trong lúc thu ảnh. UserSet lưu cấu hình thực tế sau khi dừng thu ảnh. Mục tiêu xám của ứng dụng thuộc phiên web.

Backend giữ nguyên kết nối, tạm dừng thu ảnh nếu đang chạy, chọn `UserSetSelector=UserSet1`, gọi `UserSetSave` một lần rồi đặt `UserSetDefault=UserSet1`. Lệnh lưu các thông số camera hỗ trợ trong UserSet, kể cả ngoài ba ô Image Quality. Không chuyển sang preset khác khi lỗi. Sau khi SDK xác nhận dừng, backend vẫn thử bật lại thu ảnh nếu khôi phục gói GigE, lưu hoặc chọn cấu hình khởi động bị lỗi. Camera đang dừng vẫn dừng.

Nếu đã tối ưu kích thước gói GigE, backend phải khôi phục và đọc lại đúng giá trị ban đầu trước khi lưu. Nếu chưa xác nhận được, backend trả HTTP 503 và không gọi `UserSetSave`. Khi thu ảnh trở lại, backend áp dụng lại kích thước tối ưu của phiên.

HTTP 200 xác nhận đã lưu `user_set="UserSet1"`. Phản hồi gồm trạng thái kết nối cuối cùng và `startup_set` cho biết SDK có xác nhận chọn UserSet1 khi bật nguồn hay không. Kiểm tra riêng `streaming` để biết thu ảnh đã bật lại chưa.

HTTP 409 khi phiên, trạng thái thu ảnh hoặc thông số đã đổi. Đọc lại dữ liệu và yêu cầu người dùng xác nhận lại. HTTP 422 khi dữ liệu sai. HTTP 503 khi chưa xác nhận được việc lưu. Nếu lỗi hoặc mất phản hồi, kiểm tra camera trước khi quyết định lưu lại.

## Live stream

Gửi `{"device_id":"GigE:mac:02:AB:CD:EF:00:01"}` tới `POST /api/camera/start-stream` hoặc `POST /api/camera/stop-stream`. Cả hai trả về trạng thái kết nối ở trên. ID khác camera đang mở hoặc chưa kết nối trả 409. Stop giữ kết nối. Khi ngắt camera, backend dừng luồng đọc trước khi đóng và hủy handle.

Với GigE trực tiếp, Start chỉ ghi và xác minh `GevSCPSPacketSize` khi SDK đề xuất giá trị hợp lệ khác giá trị gốc. Nếu dò hoặc ghi thất bại, backend ghi cảnh báo và giữ kích thước gốc khi xác nhận được. Stop, ngắt kết nối và lỗi khởi động đều khôi phục kích thước gốc sau khi SDK dừng thu ảnh. Không có thao tác đọc hoặc ghi kích thước gói trên từng frame.

Trước khi đổi kích thước gói, backend lưu cặp giá trị gốc và tạm theo ID camera trong `storage/gige/`. Nếu không ghi được bản khôi phục, Start giữ kích thước hiện tại. Nếu mất kết nối hoặc khởi động lại backend, Connect nhận diện giá trị tạm còn sót lại. Lần Start, Stop, Apply hoặc ngắt kết nối tiếp theo khôi phục và xác minh giá trị gốc trước khi xóa bản ghi. Nếu camera đã đổi sang giá trị khác bên ngoài ứng dụng, backend giữ nguyên cấu hình mới.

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

## Recording (MP4 tạm thời)

`POST /api/camera/start-recording` nhận `{"device_id", "connection_id"}` khi camera đang `streaming` và đã có frame đầu tiên. Backend chạy một worker thread nền tách khỏi luồng đọc ảnh MVS, hàng đợi có giới hạn (tối đa 8 frame / 64 MB) để không cản Live View và pipe pixel thô sang FFmpeg H.264 fragmented MP4 trong `storage/recordings/tmp/`. Binary FFmpeg được cài sẵn qua `imageio-ffmpeg` trong `requirements.txt` (có thể ghi đè bằng `FFMPEG_PATH` trong `.env` hoặc `vendor/ffmpeg/ffmpeg.exe`).

`POST /api/camera/stop-recording` flush và đóng file MP4, phát trạng thái qua Socket.IO `camera-recording`, rồi trả `recording_id` (UUID 32 ký tự hex) dùng một lần. Client tải file qua `GET /api/camera/recording-files/{recording_id}` hoặc hủy qua `DELETE /api/camera/recording-files/{recording_id}`. **Server xóa file tạm ngay lập tức** sau khi gửi xong response tải xuống, khi hủy, khi bắt đầu lượt quay mới, hoặc khi tắt/khởi động lại backend.

Trong lúc đang quay, **Apply UserSet1** và **Reboot Camera** trả HTTP `409`; **Stop acquisition**, **Disconnect** và mất kết nối đột ngột tự dừng và đóng file trước khi ngắt. Lỗi đĩa đầy (`< 128 MB`), đổi kích thước/định dạng frame hoặc lỗi FFmpeg chỉ dừng job quay và phát `state = "error"` qua `camera-recording`, không làm dừng Live View.

## ROI (MySQL)

`GET /api/camera/roi?device_id=...&connection_id=...` đọc hồ sơ ROI đã lưu trong bảng `camera_roi_profiles` theo khóa phần cứng bền vững (`{transport}:{serial}` → `mac:...` → `id:...`) của camera đang kết nối. Các thiết bị quét thấy trong `scan_devices` và lúc `connect_device` đều được tự động upsert vào `camera_devices`.

`POST /api/camera/roi` nhận `{"device_id", "connection_id", "enabled", "rect": {"x", "y", "width", "height"}, "frame_width", "frame_height"}`, xác thực phiên kết nối (`409`), khóa chỉnh sửa khi **Live Detect** đang chạy (`409`), kiểm tra biên khung ảnh (`422`), lưu vào `camera_roi_profiles` kèm `updated_by_client_id` (từ header `x-client-id`) rồi phát Socket.IO `camera-roi` cho các tab đang mở.

## Kiểm tra

Từ thư mục gốc, chạy bộ kiểm tra camera bằng SDK giả lập. Bộ kiểm tra không mở camera thật và không cần chạy Uvicorn.

```powershell
.\.venv\Scripts\python.exe -m unittest backend.features.cameras.test_camera
```

Khi thay đổi payload hoặc trạng thái Socket.IO, chạy thêm `npm --prefix frontend test` để kiểm tra quy tắc xác thực và đồng bộ của FE.
