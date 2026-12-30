# Detection Feature (Backend)

Backend tối giản cho trang Detect ở bước `Start Detect`. Thuật toán thật (`run_paper_break`, `run_spot_detection`) chưa được nối — engine đang dùng pass-through trong `core/pipeline_steps.py`.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/detection/status` | Trạng thái hiện hành (`idle` / `running` / `error`) |
| `POST` | `/api/detection/start` | Kiểm tra phiên camera (`409`), validate ROI (`422`), khởi chạy `LiveDetectionWorker` gắn sink vào `StreamRuntime` và phát `detection-state` |
| `POST` | `/api/detection/stop` | Dừng `LiveDetectionWorker` đang chạy, gỡ sink và phát `detection-state` về `idle` |

## Socket.IO Events

- `detection-state`: trạng thái hiện hành (`DetectionStatusResponse`)
- `detection-error`: lỗi xử lý

## Guarantees

- **Single acquisition source:** Đọc qua `CameraService` / `StreamRuntime` (`add_frame_sink`); không import `mvs.py` và không mở handle SDK thứ hai.
- **Session & ROI safety:** Request `(device_id, connection_id)` cũ trả `409`. ROI ngoài khung trả `422` thay vì fallback toàn khung. Bỏ ROI (`roi: null`) sẽ kiểm tra toàn khung `(0, 0, width, height)`.
- **Placeholder pipeline:** `core/detection_engine.py` gọi `run_paper_break` → `run_spot_detection` trong `core/pipeline_steps.py`.
