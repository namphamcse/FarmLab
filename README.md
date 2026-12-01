# Virtual Farm Lab

Phân công hiện hành: [TASK_ASSIGNMENT.md](TASK_ASSIGNMENT.md), ưu tiên khi khác bản cũ.

Khung monorepo cho dự án Distributed Farm Simulation Platform, dựa trên
[kế hoạch theo feature](Virtual_Farm_Lab_Feature_Based_Plan.md) và
[đặc tả chức năng](Virtual_Farm_Lab_Application_Features.md).

**Trạng thái: đã có UI demo; backend/engine vẫn là scaffold.** Web có dashboard,
quản lý nông trại, điều khiển, lịch sử và giám sát Worker bằng dữ liệu mẫu.
Tạo/sửa farm, lifecycle và actions chỉ cập nhật state trong phiên trình duyệt;
tải lại trang sẽ đặt lại dữ liệu. Biểu đồ không chạy engine hoặc nhận telemetry.
API chỉ có `/health` và `/docs`; router chưa đăng ký endpoint nghiệp vụ.
Worker/Consumer vẫn báo chưa hiện thực rồi kết thúc.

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
    migrations/versions/          Migration do từng owner bổ sung
services/
  simulation-worker/
    engine/                      Weather/clock (F1), soil/NPK (F2), core (chung)
    runtime/                     Runner, transport, assignment (F3)
    config/                      Tham số mô hình cần nhóm thống nhất
  telemetry-consumer/            Persistence, dedup, realtime (F3)
shared/contracts/                JSON Schema và payload mẫu, cả nhóm review
infrastructure/rabbitmq/         Vị trí cấu hình broker (F3)
tests/                           Vị trí unit, integration, E2E tests
```

## Chạy khung bằng Docker

Cần Docker Engine và Docker Compose. Tại thư mục gốc, tạo cấu hình local
(bỏ qua bước copy nếu đã có `.env`):

```powershell
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build
```

- Web UI demo: <http://localhost:3000>
- FastAPI docs: <http://localhost:8000/docs>
- API liveness: <http://localhost:8000/health> (không kiểm tra DB/broker)
- RabbitMQ management: <http://localhost:15672>, tài khoản theo `.env`
- PostgreSQL: `localhost:5432`, thông tin theo `.env`

Compose khai báo đủ Web, API, PostgreSQL, RabbitMQ, 2 Worker và Consumer.
**Hai Worker và Consumer sẽ ở trạng thái Exited (0)** vì entrypoint chỉ là
placeholder. Đây chưa phải demo hệ phân tán; các thành viên cần hiện thực vòng
lặp xử lý trước khi các service này có thể chạy thường trực. Không có bảng DB,
migration nghiệp vụ, queue/binding hay dữ liệu mẫu được tự động tạo.

```powershell
docker compose down
```

Lệnh trên giữ lại volume dữ liệu. Các port chỉ bind `127.0.0.1` cho phát triển local.
Dockerfile web dùng development server; cấu hình production là việc tiếp theo.

## Chạy từng phần trên máy

Node.js 22+ và Python 3.12+. Web:

```powershell
cd apps/web
npm ci
npm run dev
```

API (từ thư mục gốc, dùng venv riêng để không thay đổi Python hệ thống):

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r apps/api/requirements.txt
.venv/Scripts/python -m uvicorn app.main:app --app-dir apps/api --reload
```

Chạy stub Worker/Consumer từ gốc bằng `python services/simulation-worker/main.py`
hoặc `python services/telemetry-consumer/main.py`. Chúng chỉ in thông báo scaffold.
Các biến kết nối DB/broker mới được chuẩn bị trong Compose; thành viên sẽ thêm
phần đọc cấu hình và kết nối khi hiện thực. Nếu chạy service ngoài Docker,
hostname DB/broker cần là `localhost`.

## Quy ước bàn giao

- Người 1: farm, weather/clock, DB core/Alembic, HTTP client và History API/UI.
- Người 2: actions, publisher, SimulationState, Soil/NPK và UI điều khiển.
- Người 3 hiện thực lifecycle, worker runtime, consumer, WebSocket,
  worker monitor và migration/hạ tầng chung.
- UI là bản demo tương tác. Các file API/engine TODO/stub vẫn là điểm bắt đầu;
  không coi UI demo là feature end-to-end đã hoàn thành.
- Contract trong `shared/contracts` là bản nháp từ tài liệu, cần cả 3 review
  trước khi code; không tự ý đổi tên field hoặc đơn vị.
- Mỗi run chỉ có một Worker ghi state; API không chạy simulation engine.
- Mỗi feature tự viết migration cho bảng mình sở hữu và test theo tiêu chí
  nghiệm thu trong kế hoạch. Không tạo migration rỗng để giả lập bảng đã có.
- Nhánh theo feature, ví dụ `feature/farm-setup`, `feature/irrigation`,
  `feature/live-dashboard`. Nội dung PR cần nêu cách test/demo.

Chi tiết phần cần chốt: [contracts](shared/contracts/README.md).
UI có xuất CSV dữ liệu lịch sử mẫu; chưa xuất lịch sử từ backend.
Chưa hiện thực auto-irrigation, checkpoint, failover hay recovery.

## Kiểm tra khi bắt đầu hiện thực

```powershell
docker compose config --quiet
cd apps/web
npm run typecheck
npm run build
```

Các thư mục test hiện chỉ giữ vị trí và ghi phạm vi kiểm thử; chưa có test nghiệp
vụ. Python dependencies nằm trong `requirements.txt` từng service;
`requirements-dev.txt` chứa công cụ kiểm thử. Frontend đã có `package-lock.json`
và dùng `npm ci`. Nhóm vẫn cần khóa Python dependency/image khi thống nhất môi trường.
