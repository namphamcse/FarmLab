# VIRTUAL FARM LAB — KẾ HOẠCH PHÁT TRIỂN THEO FEATURE (3 NGƯỜI)

> **Môn học:** Distributed Systems  
> **Sản phẩm:** Virtual Farm Lab — Distributed Farm Simulation Platform  
> **Thời gian dự kiến:** 4 tuần  
> **Nguyên tắc chia việc:** **Vertical slice / feature ownership**. Mỗi thành viên chịu trách nhiệm **đầu-cuối** cho các tính năng mình nhận: giao diện (nếu có) → API → nghiệp vụ / simulation → dữ liệu / message → kiểm thử. **Không chia theo kiểu 1 người Frontend, 1 người Backend, 1 người Worker.**

---

## 1. Mục tiêu dự án

Xây dựng **nông trại ảo tương tác** cho phép:

1. Tạo nông trại và cấu hình điều kiện ban đầu: thời tiết, loại đất, diện tích, độ ẩm đất, thời gian mô phỏng.
2. Sinh **luồng dữ liệu cảm biến** có quan hệ nhân–quả: nhiệt độ, độ ẩm không khí, ánh sáng, mưa, gió, độ ẩm đất, N/P/K.
3. Tưới nước, bón phân, đổi thời tiết; các hành động phải làm thay đổi trạng thái nông trại dựa trên mô hình, **không cộng số tùy ý**.
4. Bắt đầu/tạm dừng/tiếp tục/dừng/reset mô phỏng; quan sát dữ liệu realtime, sự kiện và lịch sử.
5. Chạy nhiều nông trại trên **nhiều Simulation Worker** độc lập và có thể trình diễn giao tiếp bất đồng bộ, phân phối tải, fault isolation. Nếu còn thời gian, bổ sung checkpoint, failover và recovery.

**Phạm vi:** Mô phỏng bằng phần mềm, không cần cảm biến/máy bơm thật; không bắt buộc mô hình Edge–Fog–Cloud.

### 1.1. Công nghệ thống nhất

| Thành phần | Lựa chọn | Vai trò |
|---|---|---|
| Frontend | Next.js + TypeScript + TailwindCSS + Recharts | Giao diện và biểu đồ |
| API / Realtime | FastAPI + WebSocket | API và stream đến trình duyệt |
| Simulation | Python + NumPy (nếu cần) | Tính toán môi trường/đất/dinh dưỡng |
| Message Broker | RabbitMQ | Command và telemetry/event bất đồng bộ |
| Database | PostgreSQL + SQLAlchemy + Alembic | Cấu hình, lệnh, phiên chạy, lịch sử |
| Deployment | Docker Compose | Chạy các service và ít nhất 2 Worker |
| Test | Pytest + HTTP API tests; Playwright tùy chọn | Unit, integration, E2E |

> RabbitMQ là lựa chọn để thể hiện message passing; không phải yêu cầu trực tiếp của đề Virtual Farm Lab. Không cần thêm Kafka/MQTT trong MVP nếu không có yêu cầu riêng.

---

## 2. Kiến trúc tổng thể

```mermaid
flowchart TB
    U[Người dùng] --> FE[Next.js]
    FE <-->|REST / WebSocket| API[FastAPI]
    API <--> DB[(PostgreSQL)]
    API -->|Publish commands| MQ[(RabbitMQ)]
    MQ -->|Command theo worker| W1[Simulation Worker 1]
    MQ -->|Command theo worker| W2[Simulation Worker 2]
    W1 -->|Telemetry / Events| MQ
    W2 -->|Telemetry / Events| MQ
    MQ --> TC[Telemetry Consumer]
    TC --> DB
    TC -->|Realtime update| API
    API -->|WebSocket| FE
```

**Nguyên tắc kiến trúc:**

- FastAPI không trực tiếp gọi hàm `simulation.step()` bên trong request. Engine chạy thành **process/service độc lập**.
- Mỗi **simulation run chỉ có một Worker sở hữu quyền cập nhật state tại một thời điểm**.
- Broker dùng để gửi lệnh và kết quả bất đồng bộ; không dùng một queue cạnh tranh chung để ngẫu nhiên phát các lệnh stateful của cùng một run cho các Worker khác nhau.
- MVP có thể **gán run cho Worker khi start** và định tuyến command đến queue của Worker đó. Tự động chuyển quyền khi lỗi là **Advanced**.
- Telemetry có `event_id`/`sequence`; command có `command_id` để tránh xử lý trùng khi retry.
- Nếu triển khai các container trên một máy, hệ thống là phân tán ở mức process/network nhưng **không chứng minh chịu lỗi khi cả host chết**. Có thể demo trên 2 VM nếu đủ tài nguyên.

### 2.1. Luồng hoạt động mẫu

1. Người dùng tạo **Farm A** trên Next.js → FastAPI lưu cấu hình vào PostgreSQL.
2. Người dùng nhấn **Start** → Backend tạo `simulation_id`, chọn Worker đang hoạt động và gửi lệnh `START` qua RabbitMQ.
3. Worker tải cấu hình, khởi tạo state và chạy simulation tick; mỗi tick phát bản tin telemetry.
4. Telemetry Consumer ghi PostgreSQL, sau đó đẩy bản tin realtime đến WebSocket Gateway để Dashboard cập nhật.
5. Người dùng nhấn **Tưới 50L** → API ghi nhận command → RabbitMQ → đúng Worker đang sở hữu run → cập nhật state → phát event/telemetry mới.
6. Khi Worker 1 bị dừng, những run ở Worker 2 vẫn hoạt động (**fault isolation**). Nếu làm Advanced, run trên Worker 1 có thể được phục hồi ở Worker khác từ checkpoint.

---

## 3. Phân chia theo 3 feature đầu-cuối

### Tóm tắt ownership

| Người | Feature sở hữu | Frontend | API & Database | Worker / Engine | Test & Demo |
|---|---|---|---|---|---|
| **Người 1** | **F1 — Farm Setup & Weather Simulation** | Create/Edit Farm, Weather Settings | Farm CRUD, validate/config | Weather, clock, sensor base | Tạo Farm A; dữ liệu theo ngày/đêm |
| **Người 2** | **F2 — Farm Control & Soil–NPK Simulation** | Irrigation/Fertilization/Scenario Controls | Actions API, command log, publish | Cân bằng nước, NPK, nhận và áp dụng actions | Tưới 50L, bón 5kg, mưa/ngập |
| **Người 3** | **F3 — Simulation Runs, Live Monitoring & Distributed Execution** | Dashboard, Runs/History, Worker Monitor | Lifecycle API, telemetry, WebSocket, run records | Worker runner, message transport, assignment | Hai Worker, nhiều farm, worker failure |

**Không có người nào "chỉ làm FE" hay "chỉ làm BE".** Mỗi người phải có ít nhất một luồng **UI → API → xử lý → kết quả → test** chạy được cho feature của mình.

### 3.1. NGƯỜI 1 — F1: Farm Setup & Weather Simulation

**User story:** *Là người dùng, tôi muốn tạo một nông trại với cấu hình rõ ràng và xem môi trường nông trại thay đổi theo thời gian mô phỏng.*

| ID | Tác vụ | Phạm vi chi tiết |
|---|---|---|
| F1.1 | Create Farm UI | Form name, area, soil type, initial moisture, weather, speed; hiển thị validation |
| F1.2 | Farm Management UI | Danh sách farm, xem cấu hình, sửa cấu hình khi không có run đang hoạt động |
| F1.3 | Farm API | `POST /api/farms`, `GET /api/farms`, `GET /api/farms/{id}`, `PATCH /api/farms/{id}` |
| F1.4 | Config Persistence | `farms`, dữ liệu cấu hình và mặc định mô hình trong DB; migration cho feature |
| F1.5 | Simulation Clock | Tính thời gian mô phỏng độc lập thời gian thực: 1x, 60x, 360x |
| F1.6 | Weather Model | Nhiệt độ chu kỳ ngày/đêm, ánh sáng = 0 ban đêm, độ ẩm không khí, lượng mưa, tốc độ gió |
| F1.7 | Weather Presets | Sunny, Cloudy, Rainy, Storm; có thể sử dụng random seed để tái lập |
| F1.8 | Sensor Contract | Chuẩn hóa output thời tiết theo JSON/đơn vị thống nhất với người 3 |
| F1.9 | Test | Form/API validation, dữ liệu không âm/vượt khoảng, night light = 0, seed reproducibility |

**Đầu vào tham chiếu — Farm A:**

```json
{
  "name": "Farm A",
  "weather": "sunny",
  "soil": {
    "type": "loam",
    "initial_moisture_percent": 30.0
  },
  "area_m2": 100.0,
  "simulation": {
    "speed_multiplier": 60,
    "random_seed": 42
  }
}
```

**Definition of Done F1:**

- Tạo Farm A trên UI và đọc lại đúng cấu hình từ API/DB.
- Weather Model nhận config và phát được `temperature_c`, `air_humidity_percent`, `light_lux`, `rainfall_mm_h`, `wind_speed_m_s`.
- Tốc độ 60x nghĩa là **1 giây thực ≈ 1 phút mô phỏng** (không phải 60 lần publish message).
- Cùng seed, thời gian và cấu hình thì chạy lại tạo cùng kết quả mô hình trong điều kiện kiểm thử tương đương.

### 3.2. NGƯỜI 2 — F2: Farm Control & Soil–NPK Simulation

**User story:** *Là người dùng, tôi muốn tưới nước, bón phân hoặc thay đổi thời tiết và thấy đất/nutrients phản ứng hợp lý.*

| ID | Tác vụ | Phạm vi chi tiết |
|---|---|---|
| F2.1 | Control Panel UI | Tưới theo lít, bón theo kg/tỷ lệ NPK, đổi weather, bật/tắt auto-irrigation nếu làm |
| F2.2 | Scenario UI | Các nút/chế độ Normal, Drought, Heavy Rain, Storm, Over-irrigation; hiển thị lệnh đã gửi |
| F2.3 | Actions API | `POST /api/simulations/{id}/actions`; validate payload, trả `command_id` và trạng thái queued |
| F2.4 | Command Persistence | Bảng `simulation_commands`, lưu command ID, payload, status, thời điểm |
| F2.5 | Command Publishing | Publish command có `simulation_id` tới routing key của Worker sở hữu run (theo contract người 3) |
| F2.6 | Soil Moisture Model | Cân bằng nước gồm tưới, mưa, bốc hơi/thoát hơi, thấm/thoát nước; phụ thuộc soil type |
| F2.7 | Nutrient Model | N, P, K riêng biệt; tăng khi bón đúng thành phần, giảm do hấp thụ, rửa trôi |
| F2.8 | Apply Action | Worker nhận hành động, chỉ áp dụng một lần theo `command_id`, phát event `ACTION_APPLIED` |
| F2.9 | Test | Tưới làm tăng nước theo mô hình; không vượt ngưỡng vật lý; command gửi lặp không bị thực thi 2 lần |

**Yêu cầu đặc biệt về mô hình:**

- Không dùng `soil_moisture += 10` mỗi khi tưới.
- Với diện tích `A` (m²), lượng nước `V` (L), độ sâu nước tương đương là **`V / A` mm** (trước khi tính thấm và thất thoát).
- State độ ẩm đất có thể cập nhật qua mô hình cân bằng nước đơn giản: `water_next = water_current + irrigation + rain - evapotranspiration - drainage` với các thành phần cùng đơn vị mm và giới hạn theo sức chứa đất.
- Chuyển từ lượng nước sang % độ ẩm thể tích phải dùng độ sâu lớp đất mô phỏng.
- Lượng N/P/K tăng theo **thành phần phân bón và khối lượng đất**, không coi 5kg phân = tăng cố định 5 mg/kg.
- Nếu chưa có tham số thực nghiệm, dùng bộ giá trị giả định được **ghi rõ trong file cấu hình và tài liệu**; không tuyên bố mô hình là dự đoán nông học chính xác.

**Command ví dụ:**

```json
{
  "command_id": "cmd_001",
  "simulation_id": "sim_001",
  "type": "IRRIGATE",
  "payload": { "water_liters": 50.0 }
}
```

**Definition of Done F2:**

- Nhấn **Irrigate 50L** trên UI → API ghi command → RabbitMQ → Worker áp dụng → Dashboard nhận giá trị đất mới.
- Nhấn **Fertilize 5kg** với tỉ lệ NPK được cung cấp → mô hình cập nhật từng chất.
- Chọn Heavy Rain → lượng mưa đầu vào tăng, độ ẩm đất phản ứng và có thể sinh thất thoát dưỡng chất.
- Gửi lại cùng `command_id` không tưới/bón lần thứ hai.

### 3.3. NGƯỜI 3 — F3: Simulation Runs, Live Monitoring & Distributed Execution

**User story:** *Là người dùng, tôi muốn chạy nhiều phiên mô phỏng, xem realtime/lịch sử và biết hệ thống đang xử lý chúng trên những Workers nào.*

| ID | Tác vụ | Phạm vi chi tiết |
|---|---|---|
| F3.1 | Run Control UI | Start, Pause, Resume, Stop, Reset; trạng thái READY/RUNNING/PAUSED/STOPPED |
| F3.2 | Live Dashboard UI | Sensor cards, Recharts realtime, simulated clock, trạng thái kết nối |
| F3.3 | History UI | Truy vấn lịch sử sensor/action, xuất CSV (nếu đủ thời gian) |
| F3.4 | Worker Monitor UI | Worker Online/Offline; run đang gán cho từng Worker |
| F3.5 | Lifecycle API | `POST /api/farms/{id}/simulations`, `/pause`, `/resume`, `/stop`, `/reset` |
| F3.6 | Telemetry API/WS | `GET /api/simulations/{id}/history`, `WS /ws/simulations/{id}` |
| F3.7 | Telemetry Consumer | Nhận `telemetry`, deduplicate bằng `event_id`, lưu `sensor_readings`, phát realtime |
| F3.8 | RabbitMQ & Worker Runtime | Cấu hình exchange/queues, worker runner; start tối thiểu 2 worker containers |
| F3.9 | Run Assignment | Gán mỗi run cho 1 Worker, lưu `worker_id`; định tuyến commands tới đúng Worker |
| F3.10 | DB & Deployment | `simulation_runs`, `sensor_readings`, `worker_nodes`, Compose cho toàn hệ thống |
| F3.11 | Failure Demo | Tắt Worker 1 và chứng minh farm trên Worker 2 tiếp tục; cảnh báo các run bị ảnh hưởng |
| F3.12 | Advanced (tùy thời gian) | Checkpoint, lease/ownership, failover sang Worker mới, recovery, fencing/epoch |

**Để giới hạn scope MVP:** Tối thiểu đảm bảo **fault isolation**, chưa bắt buộc chuyển run đang chạy từ Worker 1 sang Worker 2 tự động. Failover và state recovery được thực hiện sau khi 3 feature cốt lõi đã ổn định.

**Definition of Done F3:**

- Có ít nhất 2 Worker chạy độc lập và mô phỏng các farm khác nhau cùng lúc.
- Các run phát telemetry qua RabbitMQ; Dashboard nhận qua WebSocket; dữ liệu lịch sử lưu DB.
- Pause không làm đồng hồ mô phỏng tiếp tục chạy; Resume tiếp tục trạng thái trước đó.
- Tắt 1 Worker, những run trên Worker khác vẫn hoạt động; Dashboard báo đúng trạng thái các run bị ảnh hưởng.
- `docker compose up --build` khởi chạy được các thành phần với cấu hình đã tài liệu hóa.

---

## 4. Các interface phải thống nhất trước khi code

Vì mỗi người phụ trách cả frontend/backend/worker của feature, **không được tự ý đổi contract chung**. Họp chốt schema trong ngày đầu tiên.

### 4.1. Entities tối thiểu

| Entity | Trường chính | Người dẫn dắt |
|---|---|---|
| `farms` | id, name, area_m2, weather, soil_type, initial_moisture_percent, config | Người 1 |
| `simulation_runs` | id, farm_id, status, worker_id, simulated_time, speed_multiplier, random_seed | Người 3 |
| `simulation_commands` | id, simulation_id, type, payload, status, created_at, applied_at | Người 2 |
| `sensor_readings` | event_id, simulation_id, sequence, simulated_time, sensors JSON | Người 3 |
| `worker_nodes` | id, status, last_seen_at, capacity | Người 3 |
| `simulation_checkpoints` | run_id, version/epoch, state, last_applied_command, created_at | **Advanced**, Người 3 phối hợp Người 1 và 2 |

**Quy ước migration:** Mỗi feature tự viết migration cho các bảng do mình sở hữu; mọi thay đổi cross-feature phải được review trước khi merge.

### 4.2. API contract

| Method | Endpoint | Feature |
|---|---|---|
| POST | `/api/farms` | F1 |
| GET | `/api/farms` | F1 |
| GET | `/api/farms/{farm_id}` | F1 |
| PATCH | `/api/farms/{farm_id}` | F1 |
| POST | `/api/farms/{farm_id}/simulations` | F3 |
| POST | `/api/simulations/{id}/pause` | F3 |
| POST | `/api/simulations/{id}/resume` | F3 |
| POST | `/api/simulations/{id}/stop` | F3 |
| POST | `/api/simulations/{id}/reset` | F3 |
| POST | `/api/simulations/{id}/actions` | F2 |
| GET | `/api/simulations/{id}/history` | F3 |
| GET | `/api/workers` | F3 |
| WS | `/ws/simulations/{id}` | F3 |

### 4.3. Message contract

**Command:**

```json
{
  "command_id": "cmd_001",
  "simulation_id": "sim_001",
  "type": "IRRIGATE",
  "payload": { "water_liters": 50 },
  "created_at": "2026-10-24T12:00:00Z"
}
```

**Telemetry:**

```json
{
  "event_id": "evt_000001",
  "farm_id": "farm_001",
  "simulation_id": "sim_001",
  "worker_id": "worker_01",
  "sequence": 1,
  "simulated_time": "2026-10-24T12:01:00Z",
  "sensors": {
    "temperature_c": 32.5,
    "air_humidity_percent": 68.0,
    "light_lux": 58000,
    "rainfall_mm_h": 0.0,
    "wind_speed_m_s": 2.4,
    "soil_moisture_percent": 29.8,
    "nitrogen_mg_kg": 120.0,
    "phosphorus_mg_kg": 45.0,
    "potassium_mg_kg": 180.0
  }
}
```

> Các số liệu telemetry trên chỉ mang tính minh họa; thuật toán phải tự sinh kết quả thực tế theo mô hình đã chọn.

**Các message/event tối thiểu:** `SIMULATION_START`, `SIMULATION_PAUSE`, `SIMULATION_RESUME`, `SIMULATION_STOP`, `IRRIGATE`, `FERTILIZE`, `CHANGE_WEATHER`, `TELEMETRY_RECORDED`, `ACTION_APPLIED`, `SIMULATION_STATUS_CHANGED`.

### 4.4. Giao diện nội bộ giữa các model Python

Để Người 1 và Người 2 làm việc song song, thống nhất kiểu gọi hàm:

```python
# Ví dụ contract nội bộ, không bắt buộc giữ nguyên tên class
state = SimulationState.from_config(farm_config)
weather = weather_model.step(state, delta_sim_seconds)
soil = soil_model.step(state, weather, delta_sim_seconds)
nutrients = nutrient_model.step(state, soil, delta_sim_seconds)
state = state.with_updates(weather=weather, soil=soil, nutrients=nutrients)
```

- `state` là nguồn sự thật của phiên mô phỏng trong Worker đang sở hữu run.
- `delta_sim_seconds` là thời gian **mô phỏng**, không phải thời gian thực.
- `soil_model` nhận mưa/nhiệt độ từ `weather_model`, không tự sinh giá trị môi trường khác.
- Action được xếp vào hàng chờ theo `simulation_id` và áp dụng tuần tự với các ticks của run đó.

---

## 5. Giao việc theo tuần (4 tuần)

| Tuần | Người 1 — F1 | Người 2 — F2 | Người 3 — F3 | Milestone tích hợp |
|---|---|---|---|---|
| **1 — Foundation** | Farm form + CRUD; weather model + clock | Control UI mock; Soil/NPK model độc lập; action schema | Repo/Compose cơ bản; RabbitMQ; run lifecycle skeleton + dashboard mock | Chốt contract; tạo Farm A; chạy local step và xem output |
| **2 — First Vertical Slices** | Weather output đi qua Worker; presets, validation | Action API → RabbitMQ → worker; tưới/bón làm đổi state | Worker runner + 2 workers; telemetry consumer + DB + WebSocket | **End-to-end:** tạo farm → start → chart → irrigate → chart đổi |
| **3 — Feature Complete** | Hoàn thiện weather scenarios, seed/clock tests | Scenario controls, rainfall–soil–NPK coupling, idempotency | Run history, worker monitor, pause/resume, phân phối nhiều farm | Nhiều farm và hai Worker chạy song song; chức năng chính ổn |
| **4 — Test & Demo** | Model/unit tests, giải thích giả định vật lý | Actions/integration tests, command retry | Distributed fault demo, deployment, telemetry dedup; Advanced recovery nếu kịp | E2E, benchmark ngắn, kịch bản demo, tài liệu |

**Quy tắc tiến độ:** Sau mỗi tuần phải demo được một luồng user-facing; không để tới tuần 4 mới ghép giao diện, API và Engine.

---

## 6. Kịch bản nghiệm thu theo feature

### F1 — Farm & Weather

- [ ] Tạo Farm A: sunny, loam, 30%, 100 m², 60x.
- [ ] Reload trang vẫn còn farm và cấu hình.
- [ ] Đêm ánh sáng bằng 0; ban ngày có chu kỳ hợp lý.
- [ ] Chọn kịch bản mưa thì rainfall khác 0 theo cấu hình.
- [ ] Cùng seed và initial state tái lập được cùng chuỗi kết quả.

### F2 — Farm Interaction

- [ ] Tưới 50L được lưu thành command và áp dụng lên đúng run.
- [ ] Độ ẩm đất tăng theo model (không tăng một số % cố định).
- [ ] Bón phân làm N, P, K thay đổi theo thành phần phân.
- [ ] Heavy Rain làm tăng lượng nước; thoát nước/rửa trôi được mô phỏng theo giả định.
- [ ] Gửi lại command ID không gây tác động kép.

### F3 — Runs & Distributed System

- [ ] Start/Pause/Resume/Stop/Reset đúng state machine.
- [ ] Hai Workers chạy hai farm khác nhau cùng lúc, không trộn telemetry.
- [ ] Dữ liệu xuất hiện trên WebSocket và được lưu DB.
- [ ] Tắt Worker 1, Worker 2 vẫn chạy; UI báo Worker 1 offline.
- [ ] Restart Telemetry Consumer: message còn trong durable queue được xử lý tiếp (theo cấu hình persistence/ack).
- [ ] **Advanced:** Worker 2 tiếp nhận run từ Worker 1 và phục hồi từ checkpoint mà không ghi trùng actions.

### Test E2E xuyên suốt cả 3 feature

**Create Farm A → Start 60x → Observe Sunny → Irrigate 50L → Fertilize 5kg → Switch Heavy Rain → View History → Kill Worker 1 → Confirm unaffected farm on Worker 2.**

---

## 7. Yêu cầu Distributed Systems: MVP so với Advanced

| Khái niệm | MVP bắt buộc | Advanced nếu đủ thời gian |
|---|---|---|
| Multiple processes / network | API, broker, consumer, workers tách service | Triển khai trên 2 VM/host |
| Asynchronous messaging | Commands + telemetry qua RabbitMQ | Dead-letter queue, retry policy chi tiết |
| Concurrency | Nhiều farm chạy trên ≥2 Workers | Benchmark 1/2/3+ Workers |
| Fault isolation | Worker 1 lỗi, Worker 2 tiếp tục | Tự động reassignment run bị lỗi |
| State management | Một run chỉ do một Worker ghi; status rõ ràng | Checkpoint và state recovery |
| Consistency | Command ID, event ID, dedup căn bản | Durable idempotency và fencing bằng lease/epoch |
| Reliability | Durable telemetry queue, ack sau khi lưu DB | Outbox/inbox, xử lý crash ở mọi bước |

**Không nên tuyên bố "không mất một byte dữ liệu" nếu chưa chứng minh được bằng test.** Durable queue và ack chỉ là một phần; cần cơ chế nhất quán giữa trạng thái Worker, message và DB.

---

## 8. Quy tắc làm nhóm để không bị chồng chéo

1. **Mỗi feature có một owner end-to-end.** Owner tự tạo UI, API, DB migration (nếu cần), phần Worker liên quan và test.
2. **Schema/API/message phải thống nhất trước khi code.** Thay đổi cấu trúc dùng chung qua PR và yêu cầu 2 người còn lại review.
3. **Thư mục dùng chung:** `shared/contracts` chứa Pydantic schemas / TypeScript types hoặc JSON Schema; đồng bộ phiên bản, tránh tự đoán tên field.
4. **Tích hợp theo vertical slice:** feature chạy được end-to-end mới được đánh dấu Done, không tính "xong UI nhưng chưa nối API".
5. **Code ownership không có nghĩa độc quyền:** Thành viên khác được sửa module khi cần nhưng phải nhờ owner review.
6. **Người 3 dẫn dắt setup hạ tầng chung**, không đồng nghĩa phải một mình sửa mọi lỗi Docker/broker; cả nhóm cùng chịu trách nhiệm chạy được môi trường.
7. **Mỗi PR phải có cách test/demo** và ảnh/video/log chứng minh nếu phù hợp.
8. **Ưu tiên đúng bài toán:** vật lý mô phỏng và khả năng tương tác là cốt lõi; failover nâng cao triển khai sau khi MVP ổn định.

---

## 9. Cấu trúc repository đề xuất

```text
virtual-farm-lab/
├── apps/
│   ├── web/                    # Next.js: chia route/components theo feature
│   │   └── src/features/
│   │       ├── farm-setup/      # Người 1
│   │       ├── farm-control/    # Người 2
│   │       └── simulations/     # Người 3
│   └── api/                    # FastAPI: chia routers/services theo feature
│       └── app/features/
│           ├── farms/           # Người 1
│           ├── actions/         # Người 2
│           └── runs/            # Người 3
├── services/
│   ├── simulation-worker/
│   │   ├── engine/
│   │   │   ├── weather.py       # Người 1
│   │   │   ├── clock.py         # Người 1
│   │   │   ├── soil.py          # Người 2
│   │   │   ├── nutrients.py     # Người 2
│   │   │   └── core.py          # Integration contract, cả nhóm review
│   │   └── runtime/             # Người 3, Người 1/2 tích hợp
│   └── telemetry-consumer/      # Người 3
├── shared/
│   └── contracts/               # Chốt chung, review cả 3
├── infrastructure/
│   └── rabbitmq/
├── tests/
│   ├── e2e/
│   └── integration/
├── docker-compose.yml
└── README.md
```

Các thư mục kỹ thuật được dùng chung nhưng **task/PR chia theo feature**, ví dụ `feature/farm-setup`, `feature/irrigation`, `feature/live-dashboard`; không tạo nhánh `frontend` hoặc `backend` cho cả dự án.

---

## 10. Tiêu chí hoàn thành toàn dự án

### MVP (bắt buộc)

- [ ] Người dùng tạo được farm và cấu hình môi trường ban đầu.
- [ ] Weather, soil moisture và N/P/K được mô phỏng theo state và các tham số đã định nghĩa.
- [ ] Có các hành động tưới, bón phân và thay đổi thời tiết.
- [ ] Start/Pause/Resume/Stop/Reset có thể dùng từ trình duyệt.
- [ ] Dashboard nhận telemetry gần realtime và xem được lịch sử.
- [ ] API, RabbitMQ, Telemetry Consumer và ≥2 Workers chạy thành các service độc lập.
- [ ] Có ít nhất hai farm chạy trên hai Workers khác nhau.
- [ ] Tắt một Worker không làm farm ở Worker còn lại ngừng hoạt động.
- [ ] Nhóm demo được một quy trình hoàn chỉnh từ giao diện, không cần thao tác API thủ công.

### Advanced (chỉ triển khai khi MVP hoàn tất)

- [ ] Tự động chuyển run sang Worker khác sau sự cố.
- [ ] Khôi phục từ checkpoint và xử lý các message đang chờ.
- [ ] Worker ownership bằng lease + fencing token/epoch.
- [ ] So sánh throughput/latency khi tăng số Worker.
- [ ] Chạy trên nhiều VM để minh họa node/network failure.
- [ ] So sánh kết quả hai thuật toán điều khiển tưới trong cùng scenario và random seed.

---

## 11. Kết luận phân công

| Thành viên | Feature chính | Tiêu chí bàn giao quan trọng nhất |
|---|---|---|
| **Người 1** | **Farm Setup & Weather Simulation** | Tạo Farm A từ UI; config lưu DB; model thời tiết/clock hoạt động |
| **Người 2** | **Farm Control & Soil–NPK Simulation** | Tưới/bón/đổi weather từ UI → API → Worker → state mới |
| **Người 3** | **Simulation Runs, Live Monitoring & Distributed Execution** | Start nhiều farm trên ≥2 Workers; realtime/history; fault isolation |

**Triết lý triển khai:** Một người **sở hữu một nhóm chức năng hoàn chỉnh**, thay vì chỉ chịu trách nhiệm một tầng kỹ thuật. Nhờ đó cả nhóm đều được thực hành frontend, backend, luồng message và logic phân tán; đồng thời dự án vẫn chứng minh được yêu cầu Virtual Farm Lab và Distributed Systems.
