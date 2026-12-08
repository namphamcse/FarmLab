# Virtual Farm Lab

Virtual Farm Lab là dự án mô phỏng nông trại cho môn Hệ phân tán. Mục tiêu MVP
là chạy nhiều phiên trên hai Worker và theo dõi thay đổi của nông trại từ dashboard.

**Hiện trạng.** Web mặc định đọc, tạo và sửa farm qua FastAPI và PostgreSQL.
Màn hình lịch sử đọc số đo và lệnh đã lưu theo phiên. F1 có DB session dùng
chung, đồng hồ ảo và thời tiết theo seed. F2 có mô hình đất/NPK và Actions API.
Worker runtime và Consumer vẫn là khung, nên lịch sử trên DB mới sẽ trống
cho đến khi có phiên và dữ liệu được ghi. Alembic tạo đủ sáu bảng.

Xem [hướng dẫn frontend và điểm nối API](apps/web/README.md).

## Cấu trúc và ownership

```text
apps/
  web/src/
    app/                         Next.js App Router, giao diện dashboard
    features/farm-setup/          F1 — Người 1
    features/farm-control/        F2 — Người 2
    features/simulations/         F3 — Lifecycle/live/Workers
    features/history/             F1 — History
    components/                  Thành phần UI dùng chung
    lib/                         HTTP / WebSocket client trong tương lai
  api/
    app/features/farms/           F1 — router, schema, service, repository, model
    app/features/actions/         F2 — router, schema, service, repository, model
    app/features/runs/            F3 — Lifecycle/workers
    app/features/history/         F1 — History queries
    app/core/                     Cấu hình và kết nối dùng chung
    migrations/versions/          Ba migration MVP và các revision về sau
services/
  simulation-worker/
    engine/                      Weather/clock (F1), soil/NPK và SimulationState (F2)
    runtime/                     Runner, transport, assignment (F3)
    config/                      Tham số vật lý của mô hình
  telemetry-consumer/            Persistence, dedup, realtime (F3)
shared/contracts/                Quy ước API, JSON Schema và bản tin mẫu
infrastructure/rabbitmq/         Vị trí cấu hình broker (F3)
tests/                           Vị trí unit, integration, E2E tests
```

## Chạy khung bằng Docker

Cần Docker Engine và Docker Compose. Chạy từ thư mục gốc:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up --build
```

- Web: <http://localhost:3000>
- FastAPI docs: <http://localhost:8000/docs>
- API liveness: <http://localhost:8000/health> (không kiểm tra DB/broker)
- RabbitMQ management: <http://localhost:15672>, tài khoản theo `.env`
- PostgreSQL: `localhost:5432`, thông tin theo `.env`

Compose khai báo đủ Web, API, PostgreSQL, RabbitMQ, 2 Worker và Consumer.
**Hai Worker và Consumer sẽ ở trạng thái Exited (0)** vì entrypoint chỉ là
placeholder. Khi cần DB cho phần backend, chạy ba migration Alembic để tạo
đủ sáu bảng. Lệnh dưới đây cũng dùng được khi chỉ muốn chạy PostgreSQL.

```powershell
docker compose up -d --wait postgres
docker compose run --rm --no-deps --build api python -m alembic upgrade head
docker compose run --rm --no-deps api python -m alembic current
```

Sau khi migration chạy xong, `current` hiển thị `003_commands (head)`.
Tạo farm trên web sau khi migration hoàn tất. Có thể tải lại trang để kiểm tra
dữ liệu đã lưu. Đặt `NEXT_PUBLIC_DEMO_MODE=true` trong `.env` khi muốn chạy
giao diện mô phỏng demo.

```powershell
docker compose down
```

Lệnh trên giữ lại volume dữ liệu. Các port chỉ bind `127.0.0.1` cho phát triển local.
Dockerfile web dùng development server; cấu hình production là việc tiếp theo.

## Chạy từng phần trên máy

Node.js 22+ và Python 3.12+. Chạy web trong terminal riêng:

```powershell
cd apps/web
npm.cmd ci
npm.cmd run dev
```

API (từ thư mục gốc, dùng venv riêng để không thay đổi Python hệ thống):

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r apps/api/requirements.txt
$env:PYTHONPATH = (Resolve-Path shared/python).Path
$env:DATABASE_URL = "postgresql+psycopg://farmlab:farmlab_dev@localhost:5432/farmlab"
.venv/Scripts/python -m uvicorn app.main:app --app-dir apps/api --reload
```

Chạy stub Worker/Consumer từ gốc bằng `python services/simulation-worker/main.py`
hoặc `python services/telemetry-consumer/main.py`. Chúng chỉ in thông báo scaffold.
Các biến kết nối DB/broker mới được chuẩn bị trong Compose; thành viên sẽ thêm
phần đọc cấu hình và kết nối khi hiện thực. Nếu chạy service ngoài Docker,
hostname DB/broker cần là `localhost`.

## Hướng dẫn

Sau khi lấy code về, mỗi người chạy `alembic upgrade head` theo lệnh Docker
ở trên để có sáu bảng trên DB phát triển của mình. Chuỗi
`001_farms → 002_runs_workers_readings → 003_commands` do Alembic xử lý.
Khi kiểm tra phần riêng, dùng dữ liệu mẫu đúng contract cho các phần chưa ghép.
[Các trường, đơn vị, quy tắc định tuyến và bản tin mẫu](shared/contracts/README.md)

### F1 — Nông trại, thời tiết và lịch sử

1. **Bàn giao sớm kết nối DB và model dùng chung.** Trong
   `shared/python/farmlab_shared/db/`, F1 dựng Base, cách tạo session và quy
   ước import model cho API và Consumer. F1 khai báo model `farms`, F2 khai
   báo `simulation_commands`, F3 khai báo các bảng phiên, Worker, sự kiện
   và số đo. Mỗi bảng có một định nghĩa dùng chung. Trong lúc chờ Base/session,
   F2 và F3 có thể test logic với repository giả.
2. **Nối farm và viết thời tiết.** Tạo, xem và sửa farm qua API, dùng chung
   cách gọi HTTP và xử lý lỗi ở frontend. Viết đồng hồ ảo và bốn preset thời
   tiết. Kiểm tra tạo farm rồi tải lại trang vẫn thấy dữ liệu. Kiểm tra
   đồng hồ tiến đúng tốc độ và cùng seed cho cùng chuỗi thời tiết.
3. **Làm lịch sử bằng dữ liệu mẫu.** Tạo fixture cho một phiên, vài số đo
   và lệnh mẫu để kiểm tra lọc, phân trang và trạng thái rỗng. Khi ghép,
   dùng số đo Consumer của F3 đã lưu và lệnh thật do API của F2 ghi.

### F2 — Điều khiển và mô hình đất

1. **Test mô hình bằng thời tiết mẫu.** Truyền `WeatherReading` cố định
   với mưa 0 và 6 mm/giờ. Với bước mô phỏng 30 phút, 6 mm/giờ tương đương
   3 mm nước mưa trước thất thoát. Tách ca tưới, bón phân và thoát nước để
   kiểm tra cân bằng nước và thay đổi N/P/K. Ghi rõ đơn vị và giả định của mô hình.
2. **Làm API và UI điều khiển bằng phiên mẫu.** Dùng một phiên RUNNING
   gán cho `worker_01` và một bộ gửi lệnh giả để kiểm tra payload, đích gửi,
   trạng thái lệnh và trường hợp gửi lại cùng `command_id`. UI đọc trạng
   thái từ API và số đo từ dashboard.
3. **Khi ghép**, cho Worker truyền thời tiết thật của F1 vào mô hình đất
   và thay bộ gửi giả bằng kết nối RabbitMQ. Publisher dùng `worker_id`
   của phiên để gửi đến đúng Worker. Kiểm tra gửi lại cùng ID chỉ áp dụng
   một lần và báo đúng kết quả về UI.

### F3 — Phiên, Worker và realtime

1. **Bàn giao sớm cách định tuyến.** Dựng exchange `farm.commands` kiểu
   direct và hàng đợi riêng theo Worker. Ví dụ, routing key `worker_01`
   đi vào `farm.commands.worker_01`. Cung cấp một lệnh Start mẫu để F2
   kiểm tra publisher khi hàng đợi sẵn sàng.
2. **Kiểm tra đường đi với mô hình giả.** Cho Worker trả một bộ số đo cố
   định đúng schema. Dùng phiên và lệnh mẫu để kiểm tra lifecycle và luồng
   Worker → RabbitMQ → Consumer → PostgreSQL → API → WebSocket → dashboard.
   Mỗi phiên chỉ có một Worker cập nhật trạng thái. Kiểm tra Consumer nhận
   lại cùng `event_id` chỉ lưu một lần.
3. **Khi ghép**, thay mô hình giả bằng đồng hồ và thời tiết của F1, đất
   và NPK của F2. Chạy hai farm trên hai Worker, tắt một Worker và xác nhận
   farm trên Worker còn lại vẫn gửi số đo. Thử khởi động lại Consumer để
   kiểm tra nó xử lý tiếp bản tin đang chờ.

Mỗi PR ghi cách chạy test phần riêng và dữ liệu mẫu đã dùng. Giữ nguyên tên
trường, đơn vị và routing key của MVP. Khi cần đổi schema DB, thêm revision
mới theo bảng do từng feature phụ trách. Tưới tự động, CSV từ dữ liệu thật,
checkpoint, failover và recovery thuộc Advanced.

## Mốc triển khai MVP

1. **Tuần 1** — Chạy migration có sẵn, bàn giao kết nối DB và hàng đợi, kiểm thử riêng các mô hình.
2. **Tuần 2** — Tạo farm từ giao diện, bắt đầu phiên, tưới và thấy độ ẩm cập nhật trên dashboard.
3. **Tuần 3** — Hoàn thiện điều khiển phiên, xem lịch sử và chạy hai farm trên hai Worker.
4. **Tuần 4** — Kiểm thử khi tắt một Worker hoặc khởi động lại Consumer, sửa lỗi tích hợp và tập demo.

## Kiểm tra khi bắt đầu hiện thực

```powershell
docker compose config --quiet
.venv/Scripts/python -m pip install -r apps/api/requirements.txt -r requirements-dev.txt
.venv/Scripts/python -m pytest tests/unit

Push-Location apps/web
npm.cmd test
npm.cmd run typecheck
npm.cmd run build
Pop-Location
```

Để chạy test tích hợp F1, đặt `F1_TEST_DATABASE_URL` trỏ đến PostgreSQL dành cho
kiểm thử và chạy `.venv/Scripts/python -m pytest tests/integration/test_f1_postgres.py`.
Test tạo schema riêng, áp dụng migration, kiểm tra lưu farm và lịch sử, rồi xóa schema.
