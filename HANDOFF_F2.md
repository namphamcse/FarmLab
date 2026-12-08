# Tài liệu bàn giao kỹ thuật — Feature F2 (Điều khiển, Publisher & Mô hình Đất/NPK)

Tài liệu mô tả phạm vi đã hoàn thành của phân hệ **F2**, hợp đồng giao tiếp và các điểm tích hợp trực tiếp dành cho **F1** và **F3** trong hệ thống Virtual Farm Lab.

---

## 1. Danh mục thành phần bàn giao

| Thành phần | Đường dẫn | Trạng thái |
|---|---|---|
| Tham số vật lý & quy đổi NPK | `services/simulation-worker/config/parameters.py`, `config/README.md` | Hoàn thành |
| Mô hình cân bằng nước đất | `services/simulation-worker/engine/soil.py` | Hoàn thành |
| Mô hình dinh dưỡng N/P/K | `services/simulation-worker/engine/nutrients.py` | Hoàn thành |
| Bộ áp dụng lệnh & dedup Worker | `services/simulation-worker/engine/actions.py` | Hoàn thành |
| RabbitMQ Command Publisher | `apps/api/app/core/messaging.py` | Hoàn thành |
| ORM, Schema, Service, Router Actions | `apps/api/app/features/actions/{models,schemas,repository,service,router}.py` | Hoàn thành |
| UI Điều khiển & API Client | `apps/web/src/features/farm-control/{types.ts,api.ts,hooks/use-simulation-actions.ts,components/control-panel.tsx}` | Hoàn thành |
| Bộ kiểm thử Python & Frontend | `tests/unit/f2/`, `tests/integration/test_f2_postgres_rabbitmq.py`, `apps/web/tests/farm-control.test.tsx` | Đã kiểm thử đạt |

---

## 2. Đặc tả API & Hợp đồng đã hiện thực

### REST Endpoints (`apps/api/app/features/actions/router.py`)

- **`POST /api/simulations/{simulation_id}/actions`**
  - Chấp nhận `IRRIGATE` (`water_liters > 0`), `FERTILIZE` (`fertilizer_kg > 0`, từng `% ∈ [0, 100]`, tổng `n_percent + p2o5_percent + k2o_percent <= 100`), `CHANGE_WEATHER` (`sunny | cloudy | rainy | storm`).
  - Ràng buộc vòng đời: phiên phải ở trạng thái `RUNNING`, `pending_command_id IS NULL` và đã gán `worker_id`.
  - Lưu trước khi gửi (`pending_publish` → publish RabbitMQ → cập nhật có điều kiện `queued`), trả về `202 Accepted`.
  - Idempotency theo `command_id`: trùng `(simulation_id, type, payload)` trả trạng thái hiện có (`202` nếu đang `pending_publish`/`queued`, `200` nếu đã `applied`/`failed`); khác `simulation_id`, `type` hoặc `payload` trả `409 Conflict`.
  - Lỗi kết nối/định tuyến RabbitMQ ghi `status = 'failed'`, `failure_source = 'publish'` và trả `503 Service Unavailable`; retry bằng chính `command_id` cũ sẽ tái phát hành mà không tạo bản ghi mới.
- **`GET /api/simulations/{simulation_id}/actions`**
  - Trả về `{items, total, limit, offset}` (`limit` mặc định `100`, tối đa `1000`; `offset >= 0`), sắp xếp theo `created_at ASC, command_id ASC`, chỉ lọc các loại lệnh điều khiển (`IRRIGATE`, `FERTILIZE`, `CHANGE_WEATHER`).
- **Định dạng lỗi & Timestamp**: Mọi lỗi `404` / `409` / `422` / `503` trả về cấu trúc `{error: {code, message, details}, request_id}`; toàn bộ timestamp chuẩn UTC ISO 8601 hậu tố `Z`.

### Broker Publishing (`apps/api/app/core/messaging.py`)

- `RabbitMQCommandPublisher.publish(command, worker_id=...)` gửi vào exchange `farm.commands` (`direct`, `durable=True`) với `routing_key = worker_id`, `DeliveryMode.PERSISTENT`, `publisher_confirms=True`, `on_return_raises=True` và `mandatory=True`.

---

## 3. Điểm nối tích hợp dành cho F1

1. **Shared Database & Session (`shared/python/farmlab_shared/db/`)**
   - `SimulationCommand` trong `apps/api/app/features/actions/models.py` đã khai báo sẵn cơ chế import `farmlab_shared.db.Base` (fallback về `DeclarativeBase` cục bộ khi chưa có gói dùng chung).
   - Khi F1 hoàn tất `app/core/database.py` và `farmlab_shared/db`, chỉ cần trỏ `get_actions_service` trong `apps/api/app/features/actions/router.py` về `sessionmaker` dùng chung của hệ thống.
2. **Truy vấn lịch sử (`GET /api/simulations/{id}/history`)**
   - Các lệnh thao tác được F2 ghi đầy đủ vào bảng `simulation_commands` với index `simulation_commands_run_history (simulation_id, created_at, command_id)`.
3. **Đồng bộ tham số thời tiết — đất (`services/simulation-worker/config/README.md`)**
   - Mô hình đất nhận `WeatherReading` đầu vào từ `engine/weather.py` của F1 và dùng hệ số bốc hơi tham chiếu `reference_et_mm_h = 0.18 mm/h`. F1 tham chiếu bảng tham số trong `config/README.md` để hiệu chỉnh 4 preset thời tiết cho phù hợp biên độ biến thiên độ ẩm đất.

---

## 4. Điểm nối tích hợp dành cho F3

1. **Vòng lặp Simulation Worker (`services/simulation-worker/`)**
   - **Khởi tạo đầu phiên (`SIMULATION_START`)**:
     ```python
     from config.parameters import initialize_simulation_state, to_telemetry_sensors
     state = initialize_simulation_state(farm_config, simulated_time=start_time)
     ```
     Hàm sử dụng chung `soil_depth_mm = 200.0` và nồng độ nền (`N=120`, `P=45`, `K=180` mg/kg) theo `DEFAULT_SOIL_PARAMS`.
   - **Thứ tự mỗi tick (`weather → soil → nutrients`)**:
     ```python
     from engine import nutrients, soil
     soil_balance = soil.step(state, weather_reading, delta_sim_seconds, config=farm_config)
     nutrient_stock = nutrients.step(state, soil_balance, delta_sim_seconds, config=farm_config)
     ```
   - **Xuất 9 chỉ số Telemetry**:
     ```python
     sensors = to_telemetry_sensors(updated_state, farm_config, weather=weather_reading)
     ```
   - **Thực thi Action & Dedup trong phiên**:
     ```python
     from engine.actions import apply_action
     outcome = apply_action(
         state,
         command,
         config=farm_config,
         processed_command_ids=run_processed_command_ids,
     )
     ```
     - `outcome.status == "duplicate"`: `outcome.event_type` là `None` — Worker ack message, không phát event trùng.
     - `outcome.status == "applied"`: cập nhật `state = outcome.state`, phát event `ACTION_APPLIED` (`{command_id}`).
     - `outcome.status == "failed"`: giữ nguyên `state`, phát event `ACTION_FAILED` (`{command_id, code, message}`).
2. **Lifecycle Publisher & Telemetry Consumer (`apps/api` & `services/telemetry-consumer`)**
   - API lifecycle (`START`, `PAUSE`, `RESUME`, `STOP`) có thể dùng trực tiếp `RabbitMQCommandPublisher` và `CommandPublishError` tại `apps/api/app/core/messaging.py`, dùng chung bảng `simulation_commands` (`apps/api/app/features/actions/models.py`).
   - Khi Consumer cập nhật `simulation_commands`, giữ nguyên kết quả terminal (`applied` / `failed`) để không bị ghi đè bởi `mark_queued` đến muộn từ publisher confirm.
3. **Tích hợp Frontend (`apps/web/src/features/farm-control/`)**
   - `ControlPanel` (`components/control-panel.tsx`) giữ tương thích với chế độ demo hiện tại khi chưa truyền `simulationId`.
   - Khi F3 nối quản lý phiên thực trong `apps/web/src/components/farm-workspace.tsx`, truyền prop `simulationId={activeRun.id}` vào `<ControlPanel />` để tự động bật luồng gửi lệnh qua `POST /actions`, polling trạng thái và cho phép retry giữ nguyên `command_id`.

---

## 5. Lệnh kiểm chứng

```bash
# 1. Khởi động hạ tầng và chạy migration (003_commands)
docker compose up -d --wait postgres rabbitmq
DATABASE_URL="postgresql+psycopg://farmlab:farmlab_dev@127.0.0.1:5432/farmlab" \
  .venv/bin/python -m alembic -c apps/api/alembic.ini upgrade head

# 2. Kiểm thử toàn bộ unit + integration tests Python (34/34 passed)
DATABASE_URL="postgresql+psycopg://farmlab:farmlab_dev@127.0.0.1:5432/farmlab" \
AMQP_URL="amqp://farmlab:farmlab_dev@127.0.0.1:5672/" \
  .venv/bin/python -m pytest

# 3. Kiểm thử Frontend, TypeScript và production build (16/16 passed)
cd apps/web && npm test && npm run typecheck && npm run build
```
