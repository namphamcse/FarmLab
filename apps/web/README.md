# Virtual Farm Lab UI

UI tiếng Việt dùng Next.js App Router, React, TypeScript, TailwindCSS và Recharts.
Mặc định UI nông trại và lịch sử dùng FastAPI. Chạy PostgreSQL, migration và API
theo README gốc. Để chạy riêng bản demo, đặt `NEXT_PUBLIC_DEMO_MODE=true` trong
môi trường hoặc `.env.local` tại `apps/web`.

## Chạy local

```powershell
cd apps/web
npm ci
npm run dev
```

Mở <http://localhost:3000>. Chế độ demo chạy riêng với Next.js. Chế độ mặc định
cần FastAPI và PostgreSQL đã chạy migration.

## Màn hình và tương tác

- **Tổng quan:** thẻ thống kê, chọn farm, trạng thái phiên, sensor cards, biểu đồ
  3 loại cảm biến với khoảng mẫu 12/24 giờ, NPK, nhật ký và tưới nhanh.
- **Nông trại:** tìm kiếm, tạo và sửa cấu hình đã lưu vào PostgreSQL.
  Dừng phiên trước khi sửa farm đang chạy hoặc tạm dừng.
- **Điều khiển:** Start/Pause/Resume/Stop/Reset, nhập lượng nước, lượng phân và
  tỷ lệ NPK, chọn thời tiết. Actions chỉ khả dụng khi trạng thái là đang chạy.
- **Lịch sử:** chọn farm và phiên, lọc thời gian và phân trang số đo, lệnh đã lưu.
  Chế độ demo có thêm tìm kiếm và xuất CSV dữ liệu mẫu.
- **Workers:** hai Worker minh họa và danh sách farm đang gán trong UI.
- Có menu mobile, trạng thái rỗng, thông báo thao tác, dialog dùng bàn phím,
  nhãn cho nút icon, focus indicator và hỗ trợ reduced motion.

Trong chế độ demo, dữ liệu trong `src/lib/demo-data.ts` là fixture. Chart/sensor/history và
trạng thái Online không phải telemetry thực. Không chạy thuật toán mô phỏng hoặc
thay đổi sensor khi nhấn tưới/bón. Thao tác chỉ được ghi vào nhật ký demo.
Dữ liệu local nằm trong React state, được đặt lại khi reload; không có DB hoặc
localStorage. Form chỉ có validation UI, không thay thế validation phía API.

## Điểm bàn giao theo feature

| Owner | UI đã có | Công việc tiếp theo |
|---|---|---|
| F1 | `features/farm-setup/`, `features/history/`, `lib/api-client.ts` | Farm và History đã nối API |
| F2 | `features/farm-control/components/control-panel.tsx` | Nối ID phiên thật để bật API điều khiển trong workspace |
| F3 | `features/simulations/` | Lifecycle, live dashboard, heartbeat và WebSocket |

`components/farm-workspace.tsx` ghép các màn hình và quản lý state demo.
`lib/demo-data.ts` chứa types riêng cho UI, **không phải HTTP/message contract**.
`lib/websocket.ts` là điểm nối của phần realtime F3.

Navigation hiện chuyển view trong cùng route `/`; chưa có deep link từng màn hình.
Các member có thể tách route theo feature khi thống nhất URL.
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
