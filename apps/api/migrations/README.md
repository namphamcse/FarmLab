# Schema PostgreSQL cho MVP

[mvp_schema.sql](mvp_schema.sql) là DDL tham chiếu cho model dùng chung tại
`shared/python/farmlab_shared/db`. Ba revision trong `versions/` đã đóng gói
DDL này. Dùng Alembic để khởi tạo và nâng cấp DB của nhóm.

| Revision | Owner | Bảng |
|---|---|---|
| `001_farms` | F1 | `farms`: cấu hình hiện tại của farm |
| `002_runs_workers_readings` | F3 | `worker_nodes`: heartbeat; `simulation_runs`: phiên và snapshot; `worker_events`: chống ghi trùng; `sensor_readings`: 9 số đo |
| `003_commands` | F2 | `simulation_commands`: lệnh và kết quả; thêm khóa ngoại từ phiên đến lệnh đang chờ |

Mỗi revision trỏ đến revision liền trước bằng `down_revision`. Revision 003
gỡ khóa ngoại `pending_command_in_same_run` trước khi xóa bảng lệnh lúc
downgrade. Khi schema thay đổi, thêm revision mới để các DB đã chạy chuỗi này
có thể nâng cấp. Base/session và model dùng chung thuộc phần tích hợp API.

## Chạy migration

Từ thư mục gốc, khởi động PostgreSQL rồi dùng API image để chạy Alembic một lần.
Cả nhóm có thể chạy cùng lệnh sau khi lấy code về.

```powershell
docker compose up -d --wait postgres
docker compose run --rm --no-deps --build api python -m alembic upgrade head
docker compose run --rm --no-deps api python -m alembic current
```

Nếu dùng Python local, cài `apps/api/requirements.txt`, đặt `DATABASE_URL`
theo DB phát triển rồi chạy từ thư mục gốc. Ví dụ dùng thông tin mặc định của Compose:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://farmlab:farmlab_dev@127.0.0.1:5432/farmlab"
.venv/Scripts/python -m alembic -c apps/api/alembic.ini upgrade head
.venv/Scripts/python -m alembic -c apps/api/alembic.ini current
```

`current` hiển thị `003_commands (head)` sau khi chạy đủ ba revision.
Có thể thêm `--sql` sau `upgrade head` để xem SQL mà không cần kết nối DB.
Chỉ thử downgrade trên DB thử nghiệm vì bước này xóa bảng và dữ liệu tương ứng.

## Cách đọc và ghi dữ liệu

- **Farm và phiên.** API chuyển các cột của `farms` sang cấu trúc `FarmConfig`
  lồng nhau ở contract. Mỗi phiên giữ snapshot JSONB đã validate.
  Chỉ có một phiên chưa STOPPED trên một farm, kể cả phiên READY tạo từ Reset.
  Nếu farm có phiên READY, UI dùng endpoint Start của phiên đó.
  API khóa bản ghi farm trong transaction khi PATCH và tạo/bắt đầu phiên.
- **Worker.** Worker ID là tên cấu hình, UUID dùng cho các ID còn lại.
  Consumer cập nhật `last_seen_at` bằng thời điểm nhận heartbeat mới, tính
  online theo ngưỡng 15 giây. Lưu `last_heartbeat_at` từ `occurred_at` để
  không cập nhật `last_seen_at` từ bản tin cũ hoặc phát lại. Gán Worker lúc
  Start và giữ ID đó để truy lịch sử, kể cả khi phiên đã dừng.
- **Lệnh.** Tạo command ở `pending_publish` trước khi publish. Với lệnh
  lifecycle, đặt `pending_command_id` trong cùng transaction sau khi insert
  command. Khóa ngoại bảo đảm lệnh thuộc đúng phiên. API kiểm tra đó là lệnh
  lifecycle hợp lệ. Publisher confirm chỉ chuyển `pending_publish` sang
  `queued`. Nếu Consumer đã cập nhật kết quả trước confirm, giữ kết quả đó.
  Lỗi publish dùng `failure_source = 'publish'` để phân biệt với lỗi Worker
  và xét retry cùng ID. Worker xác nhận lệnh qua event.
- **Kết quả.** Consumer ghi `worker_events` và áp dụng thay đổi trong cùng
  transaction. `event_id` chống ghi trùng cho mọi loại bản tin. Cặp phiên và
  sequence duy nhất dùng chung cho telemetry và sự kiện của phiên. Với heartbeat
  đầu tiên, tạo hàng Worker trước khi ghi event. Với telemetry, đối chiếu
  `farm_id` trong bản tin với phiên và chỉ chèn `sensor_readings` khi loại là
  `TELEMETRY`. Khi phát lại cùng event, bỏ qua cập nhật DB và chuyển tiếp
  realtime theo contract.
- **Lịch sử.** Join `sensor_readings` với `worker_events` theo `event_id` để
  lọc theo phiên, lấy sequence và tìm số đo mới nhất. Bộ lọc thời gian MVP dùng
  `worker_events.received_at` với số đo và `simulation_commands.created_at`
  với lệnh. UI dùng `simulated_time` cho trục thời gian mô phỏng.
  `last_lifecycle_sequence` theo dõi riêng sự kiện ảnh hưởng trạng thái phiên.

Ràng buộc vòng đời, nội dung JSONB, cấp UUID và cập nhật `updated_at` thuộc
service. [Quy ước API và bản tin](../../../shared/contracts/README.md)
