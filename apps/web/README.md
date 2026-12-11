# Virtual Farm Lab UI

UI tiếng Việt dùng Next.js App Router, React, TypeScript, TailwindCSS và Recharts.
Mặc định UI nông trại, phiên, điều khiển và lịch sử dùng FastAPI. Khởi động stack
Docker và chạy migration theo README gốc. Để chạy riêng bản demo, đặt `NEXT_PUBLIC_DEMO_MODE=true` trong
môi trường hoặc `.env.local` tại `apps/web`.

## Chạy local

```powershell
cd apps/web
npm ci
npm run dev
```

Mở <http://localhost:3000>. Chế độ demo chạy riêng với Next.js. Chế độ mặc định
cần FastAPI, RabbitMQ, PostgreSQL đã chạy migration, Worker và Consumer.

## Màn hình và tương tác

- **Tổng quan:** thẻ thống kê, chọn farm, trạng thái phiên, sensor cards, biểu đồ
  3 loại cảm biến với khoảng mẫu 12/24 giờ, NPK, nhật ký và tưới nhanh.
- **Nông trại:** tìm kiếm, tạo và sửa cấu hình đã lưu vào PostgreSQL.
  Dừng phiên trước khi sửa farm đang chạy hoặc tạm dừng.
- **Điều khiển:** chọn nông trại, tạo hoặc mở một phiên, theo dõi số đo trực tiếp
  và điều khiển vòng đời phiên. Khi phiên đang chạy, có thể tưới, bón phân hoặc
  đổi thời tiết và xem kết quả lệnh từ Worker.
- **Lịch sử:** chọn farm và phiên, lọc thời gian và phân trang số đo, lệnh đã lưu.
  Chế độ demo có thêm tìm kiếm và xuất CSV dữ liệu mẫu.
- **Workers:** trạng thái heartbeat và các phiên đang được gán cho từng Worker.
- Có menu mobile, trạng thái rỗng, thông báo thao tác, dialog dùng bàn phím,
  nhãn cho nút icon, focus indicator và hỗ trợ reduced motion.

Trong chế độ demo, dữ liệu trong `src/lib/demo-data.ts` là fixture. Chart/sensor/history và
trạng thái Online không phải telemetry thực. Không chạy thuật toán mô phỏng hoặc
thay đổi sensor khi nhấn tưới/bón. Thao tác chỉ được ghi vào nhật ký demo.
Dữ liệu local nằm trong React state, được đặt lại khi reload; không có DB hoặc
localStorage. Form chỉ có validation UI, không thay thế validation phía API.

## Mã nguồn theo feature

| Owner | Vị trí | Chức năng |
|---|---|---|
| F1 | `features/farm-setup/`, `features/history/`, `lib/api-client.ts` | Farm và History đã nối API |
| F2 | `features/farm-control/components/control-panel.tsx` | Gửi lệnh cho phiên đã chọn và xem kết quả |
| F3 | `features/simulations/` | Lifecycle, live dashboard, heartbeat và WebSocket |

`components/farm-workspace.tsx` ghép các màn hình và quản lý state demo.
`lib/demo-data.ts` chứa types riêng cho UI, **không phải HTTP/message contract**.
`lib/websocket.ts` là điểm nối của phần realtime F3.

Workspace chuyển giữa các màn hình trong route `/`. Route `/simulations` cho
phép mở trực tiếp một phiên hoặc tìm theo UUID của nông trại.
Giao diện dùng stylesheet chung `src/app/globals.css` và SVG nội bộ, không phụ
thuộc ảnh hoặc font từ dịch vụ bên ngoài.

## Kiểm tra

```powershell
npm run typecheck
npm run build
npm test
```

Kiểm thử UI bao gồm tạo farm qua HTTP và tải lại danh sách từ API.
Checklist sau đây dành cho chế độ demo:

1. Tạo farm mới, lọc/tìm farm, mở dashboard và Start.
2. Tưới/bón/đổi thời tiết: nhật ký cập nhật; sensor mẫu giữ nguyên.
3. Pause: actions bị khóa; Resume: mở lại; Stop: có thể sửa cấu hình farm.
4. Reset có xác nhận, trở về Ready và bỏ gán Worker.
5. Đổi loại cảm biến/khoảng thời gian; lọc lịch sử và mở CSV tải xuống.
6. Kiểm tra menu và dialog ở 390px, 768px, 1440px; Escape đóng dialog,
   Tab giữ focus trong dialog và trở về nút mở sau khi đóng.
