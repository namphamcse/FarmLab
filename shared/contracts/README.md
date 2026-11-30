# Shared contracts — draft v0.1

Các schema và payload mẫu ở đây chỉ phản ánh envelope trong kế hoạch, chưa
được ứng dụng nạp hoặc validate. Đây là điểm bắt đầu để cả 3 thành viên review;
chưa phải cam kết API đã hiện thực. JSON Schema là nguồn dùng chung ban đầu;
Python/TypeScript types cần được sinh hoặc đồng bộ từ nguồn này khi triển khai.

- `command.schema.json`: envelope chung; validation riêng cho từng `type`/payload
  thuộc F2/F3, hiện chưa quy định đủ.
- `telemetry.schema.json`: field và đơn vị sensor theo kế hoạch, chưa áp đặt
  ngưỡng vật lý khi mô hình chưa được thống nhất.
- `examples/`: ví dụ tĩnh từ tài liệu, không phải output của simulation.
- ID dùng string theo ví dụ gốc, chưa chốt UUID hoặc chiến lược tạo ID.
- Timestamp dùng ISO 8601 có timezone; nhóm thống nhất UTC khi hiện thực.

## API dự kiến

| Owner | Method | Path |
|---|---|---|
| F1 | POST, GET | `/api/farms` |
| F1 | GET, PATCH | `/api/farms/{farm_id}` |
| F2 | POST | `/api/simulations/{simulation_id}/actions` |
| F3 | POST | `/api/farms/{farm_id}/simulations` |
| F3 | POST | `/api/simulations/{simulation_id}/pause` |
| F3 | POST | `/api/simulations/{simulation_id}/resume` |
| F3 | POST | `/api/simulations/{simulation_id}/stop` |
| F3 | POST | `/api/simulations/{simulation_id}/reset` |
| F3 | GET | `/api/simulations/{simulation_id}/history` |
| F3 | GET | `/api/workers` |
| F3 | WS | `/ws/simulations/{simulation_id}` |

## Những phần nhóm cần chốt trước khi code

1. Farm create/update/read schema, default values và validation. Bản Application
   Features có xóa farm và đổi tốc độ nhưng bảng API trong kế hoạch chưa định
   nghĩa endpoint; scaffold không tự bổ sung endpoint.
2. Payload cho start/lifecycle, fertilizer, weather/scenario; error envelope,
   pagination/history filters, response queued và quy tắc retry command ID.
3. Reset tạo run mới hay reset run hiện tại; trạng thái khi Worker offline;
   cấu hình ban đầu nào được lưu vào run để tái lập.
4. Event envelope cho `ACTION_APPLIED`, `SIMULATION_STATUS_CHANGED`,
   `TELEMETRY_RECORDED`; tên command reset chưa được liệt kê trong message
   contract gốc nên chưa thêm enum command.
5. Routing theo Worker owner, heartbeat, sequence scope, timestamp và cách
   Consumer chuyển message đến API gateway ở process khác.
6. Kiểu nội bộ `SimulationState`, config và kết quả từng model. Các `object`
   trong engine stub chỉ giữ chữ ký tạm, cần thay bằng type thống nhất.

Không dùng queue cạnh tranh chung để phân phát ngẫu nhiên command stateful.
Không có schema checkpoint/failover ở giai đoạn scaffold.
