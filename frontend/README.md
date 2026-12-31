# HIK Detect Web

Frontend Vue 3, Vite và Tailwind CSS cho bản thử HIK Detect.

## Cấu trúc

- `src/App.vue` dùng khung chung `layouts/DesktopLayout.vue` để hiển thị các trang trong `src/pages/` và duy trì một kết nối Socket.IO suốt phiên.
- `src/features/<trang>/<tính-năng>/` gom tính năng theo trang. `StreamPage.vue` ghép ba khối trong `features/stream/`. `device_management/` chứa danh sách, thông tin thiết bị, `useDeviceScan.js` và `useDeviceConnection.js`. `live_stream/` và `camera_control/` hiện chứa khung xem ảnh và bảng điều khiển. `shared/` chứa helper dùng chung trong trang Stream như `useGainDisplay.js`.
- `src/stores/` chứa các store Pinia cho camera và bốn trang. `useCameraStore()` cung cấp `devices` và `selectedDevice` cho các trang. `useStreamStore()` giữ trạng thái sidebar khi chuyển trang.
- Trong `src/services/camera/`, `cameraApi.js` gửi yêu cầu HTTP để quét, kết nối, ngắt kết nối và điều khiển stream. `cameraSocket.js` nhận danh sách và trạng thái qua Socket.IO. `cameraStreamSocket.js` nhận ảnh qua WebSocket.
- `src/components/ui/` chứa các component UI dùng chung. Xem [danh sách component và trạng thái duyệt](ui-components.csv) để lọc theo trạng thái và kiểm tra nơi import trước khi dọn mã.

Xem [quy tắc đặt tên](AGENTS.md#quy-tắc-đặt-tên) cho file, component, hàm và CSS. Ví dụ `device_management/useDeviceScan.js` xuất `useDeviceScan()`. Nút Refresh gọi `handleRefresh()` rồi chuyển yêu cầu cho `requestDeviceScan()` trong Pinia.

## Danh sách camera

| Thao tác | Luồng dữ liệu |
| --- | --- |
| Refresh | `DeviceList.vue` → `useDeviceScan.js` → `requestDeviceScan()` → `cameraApi.js` → `applyDevices(results, 'http')` |
| Cập nhật từ server | `App.vue` → `cameraSocket.js` → `applyDevices(results, 'socket')` hoặc `applyConnectionStatus(status)` |
| Chọn thẻ | `selectDevice(index)` → `selectedDevice` → `DeviceInformation.vue` |
| Link | `useDeviceConnection.js` → `requestDeviceConnection()` hoặc `requestDeviceDisconnection()` → `cameraApi.js` |

Backend quét ngay khi khởi động rồi theo chu kỳ 30 giây. Khi mở trang, Socket.IO gửi lại danh sách gần nhất nếu đã quét thành công. FE không tự gọi GET theo chu kỳ. Refresh thủ công cách nhau ít nhất 5 giây tính từ lúc bắt đầu quét. Trong lúc chờ, danh sách vẫn ở Pinia và giao diện chỉ hiện tiến trình quét.

Nếu đã nhận danh sách hợp lệ qua Socket.IO trong lúc chờ GET, Pinia giữ danh sách đó. Lỗi quét chỉ ghi vào console. Một lần quét thành công trả `[]` sẽ xóa các thiết bị phát hiện trước đó.

`rowIndex` là vị trí từng dòng trong `displayDevices`. `selectedDeviceIndex` bằng `-1` khi chưa chọn. Pinia dùng `selectionKey` để giữ lựa chọn khi thứ tự thay đổi. `DeviceList.vue` chuyển `rowIndex` và `selectionKey` thành `id` và `key` cho `AppSelectableList`. `connectedDeviceId` lưu `device_id` do backend xác nhận.

`scanCooldownUntilMs` và `retryAtMs` dùng cùng mốc `performance.now()` để tính thời gian chờ. `lastUpdatedAtUnixMs` là thời điểm nhận danh sách theo `Date.now()`. Không so sánh trực tiếp hai loại mốc này.

HTTP và Socket.IO dùng chung quy tắc kiểm tra ID. ID hợp lệ có tối đa 128 ký tự và phải có ít nhất một ký tự khác khoảng trắng. ID `null` hoặc trùng không dùng được để kết nối. Nếu backend cũ bỏ hẳn trường `device_id`, Pinia lưu `null` và chỉ dùng MAC hoặc serial kèm loại kết nối để giữ lựa chọn khi khóa đó duy nhất. IP chỉ là thông tin thiết bị.

Nút Link gọi `handleConnection(device)` trên dòng được bấm. Pinia chỉ cho phép một yêu cầu kết nối hoặc ngắt kết nối tại một thời điểm. Dialog hiển thị tối thiểu 1 giây. Backend giữ một camera mở, cần ngắt camera hiện tại trước khi chuyển sang camera khác.

- Khi chưa kết nối, `connectDevice()` gửi 12 trường từ lần quét qua `POST /api/camera/connect-device`, bỏ `rowIndex` và `selectionKey` của FE.
- Khi bấm Link màu cam, `disconnectDevice()` chỉ gửi `device_id` qua `POST /api/camera/disconnect-device`. Pinia giữ danh sách và dòng đang chọn. Trạng thái mới từ Socket.IO được ưu tiên nếu HTTP trả về sau.

### Khi camera biến mất khỏi danh sách

Backend kiểm tra kết nối mỗi giây và phát `camera-connection` khi trạng thái thay đổi. Nếu lần quét mới thiếu camera đang mở hoặc có ID trùng, `displayDevices` giữ thẻ Connected từ bản ghi duy nhất gần nhất trong phiên. Thẻ này chỉ cho phép Disconnect. Dù `devices` rỗng, người dùng vẫn có thể chọn và ngắt camera trên thẻ giữ lại.

Chuyển trang giữ nguyên Pinia. Mất Socket.IO sẽ xóa trạng thái kết nối và thẻ giữ riêng. Các dòng trong danh sách quét vẫn còn. Khi tải lại trang, Pinia khởi tạo lại và nhận trạng thái từ backend. Nếu lúc đó danh sách thiếu camera đang mở, chỉ có ID nên FE chưa dựng lại được thẻ. Có thể dùng [API ngắt kết nối](../backend/features/cameras/README.md#disconnect-device) với ID từ `GET /api/camera/connection-status`.

## Control → Device

**Reboot Camera** giữ `device_id` và `connection_id` của camera đang kết nối khi mở hộp xác nhận, kể cả khi chọn thẻ khác. Cancel, Esc hoặc đổi phiên kết nối sẽ hủy xác nhận. Backend từ chối phiên cũ trước khi dừng thu ảnh, kể cả khi mở lại cùng camera. Sau khi camera khởi động lại, dùng Link để kết nối lại và Start acquisition nếu muốn tiếp tục xem ảnh.

Khi có lỗi, hộp thoại Reboot Camera hiển thị cảnh báo với nút OK. Khung Device chỉ chứa nút Reboot Camera. Cảnh báo phân biệt lệnh chưa được xác nhận với lệnh đã được nhận nhưng chưa giải phóng được handle. Mất kết nối vẫn giữ cảnh báo cho đến khi người dùng đóng hộp thoại hoặc mở phiên mới.

## Control → Image Quality

Trang Stream đọc [Image Quality](../backend/features/cameras/README.md#image-quality) khi mở trang có camera kết nối, khi đổi phiên và khi bắt đầu hoặc dừng thu ảnh. Mỗi lần đọc dùng `device_id` và `connection_id` của phiên đang mở. Đổi thẻ đang chọn không gọi API. Khi rời trang hoặc đổi phiên, FE hủy yêu cầu cũ.

Khi camera đã kết nối và chưa thu ảnh, header và slider dùng chung Exposure và Gain từ lần đọc này. Khi thu ảnh, header dùng thông số của frame đang hiển thị. Frame Rate trên slider là mức cài đặt `AcquisitionFrameRate`. FPS trên header lấy từ `ResultingFrameRate` và hiện `--` khi chưa có frame.

Thanh kéo dùng dải thao tác của Qt, giới hạn thêm theo từng camera. Exposure từ 50 đến 10.000 µs, Gain từ 0 đến 24 dB và Frame Rate từ 1 đến 100 fps. Nếu giá trị đang dùng nằm ngoài dải kéo, núm dừng ở đầu gần nhất và ô số vẫn hiển thị giá trị từ camera. Nếu hai dải không giao nhau, thanh kéo bị khóa.

Ô số giữ giới hạn từ SDK. Nếu `step` là `null`, ô số hiển thị tối đa hai chữ số thập phân khi làm tròn vẫn nằm trong giới hạn. Với Gain liên tục có mức tối đa từ 23,95 đến dưới 24 dB, ô số và header hiện 24 dB ở mức tối đa. Khi chọn 24, FE gửi đúng giới hạn camera. Các preset khác ngoài dải bị khóa. Nút ± và phím mũi tên dùng bước 50 µs, 0,1 dB và 1 fps.

Kéo thanh trượt chỉ cập nhật bản nháp. Khi thả, chọn preset, nhấn Enter hoặc rời ô số đã sửa, FE gửi một `POST /api/camera/image-quality` cho thông số vừa đổi. Các lần bấm ± được gộp trong 280 ms, riêng theo từng thông số. Rời trang hoặc đổi phiên hủy bộ hẹn giờ. Kết nối và bật/tắt thu ảnh chỉ đọc dữ liệu.

Trong khi chờ xác nhận, FE khóa thông số đang gửi. Start, Stop và Apply chờ cả bản nháp, khoảng gộp thao tác ± và các lệnh đang xếp hàng. Pinia kiểm tra lại giới hạn và bước tăng trước khi gửi từng lệnh rồi cập nhật theo số camera đọc lại, kể cả khi thiết bị làm tròn. Nếu không xác nhận được, FE đọc lại một lần và báo lỗi, không tự gửi lại lệnh ghi. Ô số và slider cùng tính bước từ số gốc, kể cả khi Gain hiển thị 24 dB.

**Apply** mở hộp xác nhận ghi đè [UserSet1](../backend/features/cameras/README.md#apply-và-userset1) bằng cấu hình hiện tại của camera và dùng bộ này khi bật nguồn. **Save** gửi một `POST /api/camera/user-set-save` kèm ba giá trị gốc lúc mở hộp thoại. Nếu có xung đột (409), FE đọc lại thông số và yêu cầu kiểm tra trước khi bấm Apply lần nữa. Cancel, Esc, đóng hộp thoại hoặc đổi phiên hay trạng thái thu ảnh trước khi xác nhận đều hủy thao tác.

Nếu đang stream, backend tạm dừng rồi bật lại thu ảnh trong cùng kết nối. FE chỉ mở lại kênh xem. Khi lưu và chọn cấu hình khởi động thành công, FE báo bằng Toast. Hộp cảnh báo chỉ mở khi chưa xác nhận được cấu hình khởi động hoặc stream chưa bật lại. FE không tự gửi lại lệnh lưu.

## Control → Auto Exposure

Đặt **Target Gray** từ 0 đến 255 bằng thanh kéo hoặc bấm ô màu để nhập mức xám. Giá trị mặc định là 110. Khi bật **Auto Exposure**, backend tính **Mean Gray** của toàn bộ ảnh gốc Mono8 và điều chỉnh Exposure theo mục tiêu. Camera cần để chế độ `ExposureAuto` ở Off cho vòng điều chỉnh của ứng dụng. Khi đang bật, ô Exposure trong Image Quality hiển thị số SDK gần nhất và chỉ cho đọc.

Vòng điều chỉnh vẫn chạy khi ẩn ảnh. **Stop acquisition** tạm dừng và **Start acquisition** tiếp tục theo mục tiêu trong cùng phiên kết nối. Tắt Auto Exposure giữ thời gian phơi sáng cuối cùng và mở lại quyền chỉnh tay nếu camera cho phép. Mục tiêu đặt lại khi mở phiên camera mới. Apply vẫn lưu cấu hình camera vào UserSet1.

## Live stream

Kết nối camera rồi bấm **Start acquisition**. `requestStreamToggle()` trong Pinia gửi ID của camera đang kết nối. Trạng thái `streaming` được đồng bộ qua `camera-connection`, kể cả khi tải lại trang.

Khi bắt đầu thu ảnh với khung xem đang hiện hoặc tải mới trang Stream lúc camera đang thu ảnh, popup **Loading camera stream** dùng cùng kiểu với popup kết nối camera. Ảnh và thông số xuất hiện cùng lúc sau ít nhất 1 giây, dùng frame mới nhất đã nhận. Nếu sau 5 giây vẫn chưa có ảnh, popup đóng để người dùng có thể bấm Stop. Kênh xem vẫn chờ ảnh. Việc chuyển qua lại giữa các trang trong ứng dụng (`KeepAlive`) hoặc tự mở lại WebSocket trong cùng lượt xem không bật lại popup và giữ nguyên trạng thái zoom, xoay, lưới, crosshair và thanh công cụ của trang Stream.

`useCameraPreview.js` mở [WebSocket nhận ảnh](../backend/features/cameras/README.md#live-stream) khi viewport đang hiện và camera đang thu ảnh. `useFrameRenderer.js` vẽ pixel vào canvas của `AppViewport` bằng WebGL2 hoặc Canvas 2D khi không có WebGL2. Sau khi vẽ, FE chờ `requestAnimationFrame` để gửi `next`. Mỗi viewport chỉ chờ một ảnh tại một thời điểm. Pinia không lưu pixel.

**ROI** là vùng kiểm tra do ứng dụng quản lý theo từng camera và lưu bền vững trong MySQL (`camera_roi_profiles`), đồng bộ tức thì giữa các tab qua Socket.IO `camera-roi`. Khi bật **Use ROI for inspection**, Live View vẫn hiển thị toàn bộ frame và phủ một lớp đen mờ lên bốn phía ngoài ROI. Lúc kéo chỉnh (`Edit`), thay đổi chỉ nằm tạm trên FE; bấm **Save ROI** hoặc bật/tắt **Use ROI** mới gửi `POST /api/camera/roi` lưu xuống MySQL kèm `updated_by_client_id`. Khi **Live Detect** đang chạy, chỉnh sửa ROI bị khóa cả trên UI lẫn backend (`409`). Frontend không gửi `Width`, `Height`, `OffsetX` hoặc `OffsetY` xuống SDK, không dừng acquisition và không cắt pixel gốc dùng cho Save frame, Histogram hay Sharpness.

Nếu riêng kênh xem ảnh bị ngắt, FE thử mở lại tối đa 5 lần với khoảng chờ tăng dần từ 250 ms đến 5 giây. Sau khi vẽ được ảnh, bộ đếm trở về 0. Lỗi dữ liệu và lỗi vẽ ảnh dừng phiên xem ngay. FE không tự kết nối lại camera hay gọi Start. Có thể dùng **Hide image** rồi **Show image** để mở lại kênh xem.

**Hide image** hoặc rời trang Stream sẽ đóng kênh xem ảnh. Backend vẫn thu và thay thế frame mới nhất. **Show image** mở lại kênh và hiển thị ảnh ngay khi nhận được. Cả **Hide image** và **Show image** đều không mở popup.

**Save frame** tải ảnh đang hiển thị dưới dạng PNG, giữ nguyên kích thước và hướng camera. Zoom, kéo ảnh, xoay và lưới nền chỉ áp dụng cho giao diện. Tên file gồm thời điểm backend nhận ảnh (mili giây Unix) và số frame nếu có. Trình duyệt dùng cài đặt tải xuống hiện tại. Cửa sổ desktop mở hộp thoại chọn nơi lưu.

**Start recording / Stop recording** chạy job quay MP4 (H.264 qua FFmpeg) trên backend độc lập với khung xem, giữ nguyên kích thước và hướng gốc ngay cả khi ẩn ảnh hoặc đổi trang. Trong lúc quay, góc trên-trái Live View hiện nhãn `REC` kèm bộ đếm thời gian đồng bộ theo `started_at_unix_ms` của backend. Khi dừng quay, hộp thoại hiện thông tin clip cùng nút **Download MP4** và **Discard**. File tạm trên server bị xóa ngay sau khi tải xuống hoặc hủy để tránh chiếm dung lượng đĩa. Trong lúc quay, **Apply** và **Reboot Camera** bị khóa; **Stop acquisition** hoặc ngắt kết nối sẽ tự dừng và chốt video trước.

**Show sharpness** đo độ nét trên toàn bộ ảnh gốc bằng phương sai Laplacian như ứng dụng Qt. Mỗi 150 ms, Web Worker nhận frame mới nhất nếu đã xử lý xong mẫu trước. **Current Score** là điểm của mẫu vừa đo. **Current Max** là điểm cao nhất trong các mẫu kể từ khi bật. Tắt Sharpness, ẩn ảnh hoặc mất phiên xem sẽ dừng đo và xóa cả hai điểm. Chức năng này không thay đổi thông số Sharpness của camera.

Nút **Show histogram** chỉ bật khi Live View đang hiển thị ảnh. Biểu đồ đếm pixel trên toàn bộ frame gốc trước khi zoom, xoay hoặc vẽ lớp phủ. Mỗi cột ứng với một mức xám từ 0 đến 255. Ảnh Mono8 được đếm trực tiếp. Ảnh RGB8 và BGR8 được chuyển sang Gray8 một lần trong Web Worker dùng chung với Sharpness. Đóng cửa sổ sẽ dừng đếm và xóa kết quả Histogram. Thao tác này không gửi yêu cầu đến backend.

**Stop acquisition** dừng thu ảnh và giữ camera kết nối. Popup **Stopping camera stream** hiện ngay khi bấm, kể cả khi đã ẩn ảnh. Popup chỉ đóng khi yêu cầu kết thúc và đã hiển thị ít nhất 1 giây.

## Detect

Trang **Detect** gồm header điều khiển (`Status`, 4 chỉ số live `Input FPS`, `Process FPS`, thời gian xử lý `ms` và số `Frame`, các nút icon `Grid` / `Fit` / `1:1` cùng nút `Start Detect` / `Stop Detect`), viewport hiển thị ảnh kèm khung ROI và mask đen vùng ngoài ROI, cùng hai panel trống chờ gắn nội dung (`Latest Spot`, `Spot Events`). Khi `Idle`, viewport lấy ảnh raw từ `/ws/camera/stream`; khi bấm `Start Detect` (`Running`), viewport tự chuyển sang `/ws/detection/stream` nhận ảnh đầu ra từ `LiveDetectionWorker` và chuyển ngược lại khi `Stop Detect`. Nút `Start Detect` chỉ bật khi camera đang stream, gửi `POST /api/detection/start` kèm ROI đang bật hoặc `null`, nhận cập nhật trạng thái/chỉ số qua Socket.IO `detection-state`, và áp dụng cooldown 3 giây kèm toast cảnh báo sau mỗi lần Start/Stop thành công; các nút `Spot reference` và `Config` chưa nối chức năng.

## Gọi component UI

Trong file Vue, dùng `@` cho thư mục `src`, ví dụ `import AppButton from '@/components/ui/AppButton.vue'`. Dùng đường dẫn tương đối cho các file cùng tính năng và module JavaScript chạy trực tiếp bằng Node.

```vue
<AppButton variant="outline" :loading="isLoading" @click="handleSave">Lưu</AppButton>
<AppButton disabled>Kiểm tra</AppButton>
<AppButton variant="navigation" :selected="page === 'stream'" @click="page = 'stream'">STREAM</AppButton>
<AppToggle v-model="automatic" label="Phơi sáng tự động" color="var(--hk-blue)" />
```

- `AppButton` hỗ trợ `primary` (mặc định), `outline`, `ghost`, `danger`, `navigation`, `attached` và `parameter`. Dùng `attached` cho nút ở mép phải thẻ thiết bị và `parameter` cho nút tăng giảm hoặc chọn nhanh trong Image Quality. `selected` đánh dấu nút `navigation` đang chọn. `color` đổi nền ở kiểu primary/attached, viền ở kiểu outline/danger/navigation và màu chữ ở kiểu ghost. `text-color` chỉnh màu chữ mặc định. `disabled` và `loading` khóa nút. `loading-label` đặt nhãn đang xử lý.
- `AppModal` nhận `v-model:open`, `title` và kích thước do nơi gọi đặt qua `width`, `height` (số tính bằng px hoặc chuỗi CSS). Kéo thanh tiêu đề hoặc dùng phím mũi tên khi tiêu đề có tiêu điểm để di chuyển. Dùng `:draggable="false"` để khóa vị trí và `:close-on-esc="false"` để tắt phím Esc.
- Bật riêng từng nút bằng `show-ok`, `show-apply`, `show-cancel` hoặc thêm nút qua slot `#actions`. OK phát `ok` và đóng. Apply phát `apply` và giữ cửa sổ mở. Cancel, × và Esc phát `cancel` rồi đóng. Histogram chỉ dùng `show-ok`.
- `AppToggle` dùng `v-model` kiểu Boolean và cần `label`. `compact` thu gọn công tắc. `color` chỉnh màu khi bật, `off-color` chỉnh màu khi tắt, `thumb-color` chỉnh màu núm khi bật. `disabled` khóa công tắc.
- `AppColorInput` nhận mã màu dạng chuỗi. Variant `grayscale` dùng giá trị số 0–255 và mở ô nhập mức xám. `AppSlider` hỗ trợ `grayscale` để vẽ dải từ đen đến trắng.
- `AppIcon` nhận `src` và `size` gồm `xs`, `sm` (mặc định), `md`, `lg`, `xl`, tương ứng 14, 16, 20, 24, 32 px ở cỡ chữ gốc 16 px. Dùng `flip-x` để lật cả hình và hướng trượt.
- Dùng `<AppIcon :src="refreshIcon" hover-motion="spin" />` trong `AppButton`. Hiệu ứng chạy một lần khi rê chuột hoặc dùng phím Tab. Mặc định là `pop`. Các kiểu khác gồm `pulse`, `slide`, `blink`, `focus`, `grid`, `trace`, `sharpen`, `reset`, `rotate-left`, `rotate-right`, `fit`, `zoom-in` và `zoom-out`.
- `play`, `stop`, `shutter`, `adjust` và `tick` tách phần giữa và viền theo khoảng trống của từng ảnh. Device List truyền `empty-icon-motion="shutter"` cho `AppPanel` và `icon-motion="tick"` cho `AppDialog` để chạy khi xuất hiện. `link-motion="join"` hoặc `"break"` cần SVG import với `?no-inline` và ba ID `upper`, `lower`, `center`.
- `AppSpinner` nhận `label` và `large` cho vòng xoay lớn. Cả `AppIcon` và `AppSpinner` kế thừa màu chữ của phần tử cha khi bỏ qua prop `color`.
- `AppToast` được gắn một lần trong `DesktopLayout.vue`, nhận thông báo qua `useToast()` với 4 mức `info`, `success`, `warning`, `error`, tự đóng sau 4 giây và tạm dừng khi rê chuột.

Màu lấy từ `tokens.css`. Khi cần đổi màu cho một nút cụ thể, truyền biến CSS đã khai báo, chẳng hạn `color="var(--hk-blue)"`.

## Chạy ứng dụng

Trong PowerShell tại thư mục gốc, dùng môi trường Python của repo. Nếu đã cài đặt, chỉ cần chạy `.\dev.cmd`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\dev.cmd
```

Trong terminal khác tại thư mục gốc, chạy Vite. Chỉ cần `npm ci` khi cài đặt hoặc cập nhật dependency.

```powershell
Set-Location frontend
npm ci
npm run dev
```

Vite phục vụ `http://127.0.0.1:5173/` và chuyển tiếp `/api`, `/ws/` và `/socket.io/` tới `127.0.0.1:8000`. Chỉ backend đọc `.env`. Nếu đổi địa chỉ backend, cập nhật proxy trong `vite.config.js`. Để mở cửa sổ desktop khi Vite đang chạy, dùng `.\.venv\Scripts\python.exe desktop.py` tại thư mục gốc.

## Kiểm tra

Mở thư mục repo trong VS Code. Nhấn **Ctrl+Shift+B** hoặc chạy `.\check.cmd` từ thư mục đó để kiểm tra mã nguồn. Xem kết quả ở Terminal. ESLint, Ruff và SonarQube for IDE báo lỗi khi soạn thảo trong **Problems** (`Ctrl+Shift+M`). Dùng `Shift+Alt+F` khi muốn định dạng file bằng Prettier hoặc Ruff.

- Frontend dùng ls-lint và ESLint để kiểm tra tên file, biến, hàm, hằng dạng literal, store và hàm xử lý sự kiện Vue. `check-files.mjs` kiểm tra thư mục tính năng, tên class CSS, token dùng chung, phụ thuộc giữa các tầng và import trực tiếp trong `ui-components.csv`. Công cụ chỉ đọc trạng thái duyệt.
- Backend dùng Ruff với nhóm `N` để kiểm tra tên Python theo PEP 8. Import Linter kiểm tra giới hạn import của router, service, Socket.IO và MVS.
- Khi duyệt mã, kiểm tra thêm ý nghĩa tên, đơn vị và tiền tố theo vai trò như `request…` và `is…`. Linter không tự suy ra đầy đủ các vai trò này.
- Hook `pre-commit` chạy cùng lệnh khi commit mã web thuộc phạm vi cấu hình. Hook không tự sửa file, không build và không gọi mạng.
- Chạy `.\check.cmd audit` riêng để tra cứu lỗ hổng của các gói npm và môi trường Python qua mạng. Lệnh không nâng cấp gói.

Khi cài máy mới, sau khi tạo môi trường và cài các gói ứng dụng, chạy từ thư mục gốc của repository.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\pre-commit.exe install --allow-missing-config
```

### Test và build

Chạy từ thư mục gốc. Test camera dùng dữ liệu giả lập, không cần khởi động server hoặc kết nối camera thật.

```powershell
npm --prefix frontend test
.\.venv\Scripts\python.exe -m unittest backend.features.cameras.test_camera
```

Trong `frontend`, dùng `npm run check:code` để kiểm tra riêng frontend. Lệnh `npm run check` chạy thêm `npm test` và `npm run build` để tạo `dist/`.
