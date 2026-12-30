# Detection Feature (Backend)

Backend cho trang Detect ở giai đoạn khung UI: các API cấu hình và kiểm tra đơn frame. Thuật toán thật (paper-presence gate, spot detector) chưa được nối — engine đang dùng các bước placeholder pass-through.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/detection/status` | Trạng thái hiện hành, `config_version`, cờ nền tham chiếu |
| `GET` | `/api/detection/configuration` | Tham số đã validate, `config_version` và tóm tắt mẫu nền |
| `POST` | `/api/detection/configuration` | Validate, áp dụng, tăng `config_version` và lưu atomic vào `storage/detection/settings.json` |
| `POST` | `/api/detection/background-sample` | Chụp mẫu nền giấy sạch schema-v1 (`level`, `sigma`, `preview_png`, `context_png`) từ frame live |
| `POST` | `/api/detection/inspect` | Kiểm tra đơn tách biệt (`live=False`, không đổi trạng thái temporal) với các PNG stage |
| `GET` | `/api/detection/results/{result_id}/artifacts/{stage}` | Lấy PNG stage đã cache (`result`, `paper_break`, `spot_gradient`, `spot_mask`) |

## Socket.IO Events

- `detection-state`: trạng thái hiện hành, `config_version`
- `detection-configuration`: cấu hình đọc lại sau khi lưu hoặc chụp nền
- `detection-error`: lỗi xử lý

## Guarantees

- **Single acquisition source:** Đọc qua `CameraService` / `StreamRuntime` multi-sink; không import `mvs.py` và không mở handle SDK thứ hai.
- **Session & ROI safety:** Request `(device_id, connection_id)` cũ trả `409`. ROI ngoài khung trả `422` thay vì fallback toàn khung. Bỏ ROI sẽ kiểm tra toàn khung `(0, 0, width, height)`.
- **Placeholder pipeline:** `core/detection_engine.py` chạy `run_paper_break` / `run_spot_detection` dạng pass-through; gắn thuật toán thật tại `core/pipeline_steps.py`.
