# Quy tắc xây dựng giao diện Vue

- Trước khi thêm hoặc sửa UI, tìm component trong `src/components/ui/` và nhóm chức năng liên quan. Nếu đã có component cùng vai trò, dùng lại qua prop, slot và sự kiện đã khai báo. Bổ sung variant, kích thước hoặc trạng thái trong component hiện có khi cần.
- Khi cần component mới, đặt phần tử dùng chung trong `src/components/ui/`, component nghiệp vụ trong `src/features/<trang>/<tính-năng>/` và khung dùng chung của màn hình trong `src/layouts/`.
- Mỗi component quản lý kiểu, kích thước, hiệu ứng và các trạng thái hiển thị của chính nó. Nơi gọi sắp xếp bố cục, truyền dữ liệu và trạng thái qua API, rồi xử lý sự kiện. Giới hạn CSS ở nơi gọi trong phạm vi bố cục, vị trí và khoảng cách giữa các component.
- Khai báo màu, font, kích thước và thời lượng hiệu ứng dùng chung trong `src/styles/tokens.css`. Ưu tiên utility Tailwind cho các kiểu đã có sẵn. Đặt CSS bổ sung cho variant hoặc trạng thái trong component sở hữu kiểu đó.
- Trước khi bàn giao, rà các phần tử vừa sửa để xác nhận component có sẵn được dùng lại, các thuộc tính truyền qua API công khai và mỗi kiểu hiển thị có một nơi định nghĩa.
- Chỉ thay đổi giao diện trong phạm vi người dùng đã yêu cầu hoặc phê duyệt rõ ràng. Với mọi thay đổi ngoài phạm vi đó (phần tử, nội dung, thông báo, trạng thái hiển thị, kiểu dáng, hiệu ứng hoặc bố cục), nêu đề xuất và chờ người dùng duyệt trước khi thực hiện.
- Việc duyệt một component chỉ áp dụng cho bản thân component. Không suy ra quyền thêm nó vào màn hình khác hoặc thay đổi giao diện từ yêu cầu sửa logic, xử lý lỗi hay dọn mã.

## Quy tắc đặt tên

- Dùng `snake_case` cho thư mục tính năng và tên trước đuôi `.test.js`. Dùng `PascalCase` cho file Vue. Component UI dùng chung bắt đầu bằng `App`, trang kết thúc bằng `Page`, khung trang kết thúc bằng `Layout`. Thành phần chung của khung như `AppHeader.vue` dùng tiền tố `App`.
- Đặt tên file composable theo hàm `use…` mà nó xuất. Store `cameraStore.js` xuất `useCameraStore`. Service nghiệp vụ kết thúc bằng `Api.js` hoặc `Socket.js`.
- Biến và hàm JavaScript dùng `camelCase`. Hằng cấu hình dùng `UPPER_SNAKE_CASE`. Ghi đơn vị cho thời gian, ví dụ `SCAN_COOLDOWN_MS` và `retrySeconds`. Hàm kiểm tra trả về Boolean dùng `is…`, `has…` hoặc `can…`.
- Hàm cục bộ gắn trực tiếp vào sự kiện Vue dùng `handle…`, kể cả khi truyền tham số. Có thể gọi thẳng `emit`, phương thức của router và store. Action gửi yêu cầu từ Pinia dùng `request…`.
- Class tự viết trong CSS dùng `kebab-case`. Biến dùng chung trong `tokens.css` bắt đầu bằng `--hk-`. Giữ nguyên utility Tailwind, tên trường HTTP và Socket.IO. Tên file SVG dùng `kebab-case` cho Phosphor, `snake_case` cho Material.

## Chú thích theo nhóm chức năng

- Trong `src/`, đặt comment `//` ngắn bằng tiếng Anh ngay trước nhóm hàm xử lý cùng một chức năng. Dùng tên nút hoặc thao tác trên giao diện để dễ tìm trong VS Code, ví dụ `// Zoom toolbar actions`. Một comment chung là đủ cho cả nhóm. Chỉ giải thích thêm khi logic khó hiểu và cập nhật comment khi hành vi thay đổi.
- Khi nhiều nút dùng chung hàm điều phối, đặt tên riêng cho từng handler cục bộ theo thao tác, ví dụ `handleFitZoom`, `handleZoomIn`, `handleZoomOut` và `handleActualZoom`. Có thể tham chiếu trực tiếp hàm đã có tên trong composable hoặc store.

## Tổ chức tính năng theo trang

- `src/router.js` khai báo điều hướng đến `src/pages/*Page.vue`. Mỗi trang ghép các khối chức năng và quản lý bố cục.
- Cấp đầu của `src/features/` theo tên trang trong router. Chỉ tạo thư mục con khi triển khai tính năng, ví dụ `src/features/stream/device_management/`. Tránh import trực tiếp tính năng của trang khác.
- Đặt component chính và composable ngay trong thư mục tính năng. Các component con đặt trong `components/`. Dọn trạng thái giao diện tạm thời như hẹn giờ đóng thông báo khi rời trang.
- Đặt các store Pinia trong `src/stores/`. Mỗi dữ liệu có một store quản lý. Các trang đọc danh sách và camera đang chọn từ `cameraStore.js`. Bố cục riêng của Stream thuộc `streamStore.js`.
- Đặt `*Api.js` và `*Socket.js` trong `src/services/<nghiệp-vụ>/`, dùng chung `src/services/http.js` và `src/services/socket.js`. `App.vue` quản lý vòng đời kết nối Socket.IO.
- Giữ `ui-components.csv` khớp với các file trong `src/components/ui/`. Khi thêm, di chuyển hoặc bỏ import, cập nhật cột nơi import trực tiếp. Việc dùng một component qua component khác không thay đổi trạng thái duyệt.

## Luồng xử lý thao tác và dữ liệu

- Component nhận sự kiện và hiển thị trạng thái. Composable dùng `handle…` cho thao tác có phản hồi giao diện. Ví dụ `handleRefresh()` hiển thị thông báo chờ theo `retryAtMs` do store trả về.
- Store quyết định có thực hiện yêu cầu hay không trong action `request…`. Khi quét thiết bị trong `device_management`, chỉ `requestDeviceScan()` kiểm tra yêu cầu đang chạy và khoảng chờ 5 giây tính từ lúc bắt đầu quét. Chọn thiết bị qua `selectDevice(index)`.
- Service kiểm tra dữ liệu đầu vào từ HTTP và Socket.IO. Hai đường cập nhật danh sách cùng gọi `applyDevices(results, source)`. Chỉ khi nhận danh sách hợp lệ mới ghi `lastUpdateSource` (`http` hoặc `socket`) và `lastUpdatedAtUnixMs` (thời điểm FE nhận dữ liệu, mili giây Unix).
- Nếu Socket.IO đã cập nhật danh sách trong lúc chờ HTTP, bỏ qua kết quả HTTP đến muộn. Lỗi quét chỉ ghi vào console và giữ nguyên dữ liệu hiện có.
- Mỗi dòng trong `displayDevices` dùng `rowIndex` cho vị trí và `selectionKey` để giữ lựa chọn. Chỉ `DeviceList.vue` chuyển hai trường này thành `id` và `key` theo API của `AppSelectableList`. Store giữ `selectedDeviceIndex` cho dòng đang chọn và `connectedDeviceId` cho kết nối. Chỉ kết nối bằng `device_id` hợp lệ và duy nhất.
- Giữ `devices` đúng với lần quét thành công gần nhất. Khi ID đang kết nối biến mất hoặc trùng, chỉ `displayDevices` được thêm thẻ ngắt kết nối từ `connectedDeviceSnapshot` nếu có. Giữ lựa chọn theo khóa duy nhất còn hiển thị, kể cả khi quét trả về `[]`.
- Khi xử lý Link, để store chặn yêu cầu chồng nhau và ưu tiên trạng thái Socket.IO mới hơn phản hồi POST. Composable quản lý thời gian hiển thị dialog. Không tự kết nối lại camera.

## Kiểm tra

- Từ `frontend`, chạy `npm run check:code` để kiểm tra tên, cấu trúc và import, rồi `npm test` để kiểm tra Pinia, HTTP, Socket.IO và component. Khi sửa giao diện, kiểm tra thao tác đã đổi trên trang thực và chạy `npm run build`.
- Khi thay đổi dữ liệu trao đổi với camera, đối chiếu [API camera](../backend/features/cameras/README.md) và chạy các test liên quan ở cả hai phía theo [hướng dẫn](README.md#kiểm-tra).
