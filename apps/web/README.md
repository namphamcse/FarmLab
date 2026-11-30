# Virtual Farm Lab UI

UI tiếng Việt dùng Next.js App Router, React, TypeScript, TailwindCSS và Recharts.
Đây là bản demo frontend; backend và simulation engine chưa được nối.

## Chạy local

```powershell
cd apps/web
npm ci
npm run dev
```

Mở <http://localhost:3000>. Không cần khởi động PostgreSQL/RabbitMQ để xem UI.

## Màn hình và tương tác

- **Tổng quan:** thẻ thống kê, chọn farm, trạng thái phiên, sensor cards, biểu đồ
  3 loại cảm biến với khoảng mẫu 12/24 giờ, NPK, nhật ký và tưới nhanh.
- **Nông trại:** tìm kiếm, lọc trạng thái, tạo/sửa cấu hình với validation đầu vào.
  Dừng phiên trước khi sửa farm đang chạy hoặc tạm dừng.
- **Điều khiển:** Start/Pause/Resume/Stop/Reset, nhập lượng nước, lượng phân và
  tỷ lệ NPK, chọn thời tiết. Actions chỉ khả dụng khi trạng thái là đang chạy.
- **Lịch sử:** tìm kiếm, lọc và xuất CSV các hàng mẫu đang hiển thị.
- **Workers:** hai Worker minh họa và danh sách farm đang gán trong UI.
- Có menu mobile, trạng thái rỗng, thông báo thao tác, dialog dùng bàn phím,
  nhãn cho nút icon, focus indicator và hỗ trợ reduced motion.

Toàn bộ dữ liệu trong `src/lib/demo-data.ts` là fixture. Chart/sensor/history và
trạng thái Online không phải telemetry thực. Không chạy thuật toán mô phỏng hoặc
thay đổi sensor khi nhấn tưới/bón. Thao tác chỉ được ghi vào nhật ký demo.
Dữ liệu local nằm trong React state, được đặt lại khi reload; không có DB hoặc
localStorage. Form chỉ có validation UI, không thay thế validation phía API.

## Điểm bàn giao theo feature

| Owner | UI đã có | Công việc tiếp theo |
|---|---|---|
| F1 | `features/farm-setup/components/farm-form.tsx`, `farm-list.tsx` | Nối Farm API; thay type demo bằng contract đã thống nhất |
| F2 | `features/farm-control/components/control-panel.tsx` | Publish actions qua API; trạng thái queued/applied/failed từ backend |
| F3 | `features/simulations/components/` | Nối lifecycle, history, heartbeat, WebSocket, export dữ liệu thật |

`components/farm-workspace.tsx` ghép các màn hình và quản lý state demo.
`lib/demo-data.ts` chứa types riêng cho UI, **không phải HTTP/message contract**.
`features/*/api.ts`, `lib/api-client.ts` và `lib/websocket.ts` vẫn là placeholder.
Khi nối backend, thay handler demo bằng client/service tương ứng và map schema
từ `shared/contracts`; không đưa logic vật lý mô phỏng vào component React.

Navigation hiện chuyển view trong cùng route `/`; chưa có deep link từng màn hình.
Các member có thể tách route theo feature khi thống nhất URL.
Giao diện dùng stylesheet chung `src/app/globals.css` và SVG nội bộ, không phụ
thuộc ảnh hoặc font từ dịch vụ bên ngoài.

## Kiểm tra

```powershell
npm run typecheck
npm run build
npm run format
```

Đã chạy TypeScript, production build và HTTP smoke check. Chưa có automated
interaction test; kiểm tra trực quan qua công cụ trình duyệt chưa hoàn tất vì
preview host không khả dụng và quyền điều khiển trình duyệt bị timeout.

Checklist bàn giao để kiểm tra trên browser:

1. Tạo farm mới, lọc/tìm farm, mở dashboard và Start.
2. Tưới/bón/đổi thời tiết: nhật ký cập nhật; sensor mẫu giữ nguyên.
3. Pause: actions bị khóa; Resume: mở lại; Stop: có thể sửa cấu hình farm.
4. Reset có xác nhận, trở về Ready và bỏ gán Worker.
5. Đổi loại cảm biến/khoảng thời gian; lọc lịch sử và mở CSV tải xuống.
6. Kiểm tra menu và dialog ở 390px, 768px, 1440px; Escape đóng dialog,
   Tab giữ focus trong dialog và trở về nút mở sau khi đóng.
