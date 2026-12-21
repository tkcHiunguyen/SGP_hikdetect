# HIK Detect Web

Ứng dụng xem ảnh camera Hikrobot trên Windows x64. FastAPI quản lý camera qua [MVS SDK](vendor/hikrobot_mvs/README.md). Vue 3 hiển thị ảnh trong trình duyệt hoặc cửa sổ pywebview.

## Cài đặt lần đầu

Mở PowerShell tại thư mục gốc của repo. Phiên bản đã kiểm tra là Python 3.10 x64 và Node.js 22.20.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
npm ci --prefix frontend
.\.venv\Scripts\pre-commit.exe install
```

## Chạy ứng dụng

1. Chạy `.\dev.cmd` để mở API tại `127.0.0.1:8000`.
2. Trong terminal thứ hai, chạy `npm --prefix frontend run dev` rồi mở [Stream](http://127.0.0.1:5173/#/stream).
3. Để dùng cửa sổ desktop, chạy `.\.venv\Scripts\python.exe desktop.py` khi cả hai server đang chạy.

Muốn đổi cấu hình backend, sao chép `.env.example` thành `.env`. Khi đổi host hoặc cổng API, cập nhật cả [proxy của Vite](frontend/vite.config.js).

Xem [API camera](backend/features/cameras/README.md) và [hướng dẫn kiểm tra mã nguồn](frontend/README.md#kiểm-tra).
