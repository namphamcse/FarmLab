# Contracts MVP

Phần giao tiếp giữa các mô hình và các tiến trình dùng kiểu Python, JSON Schema
và ví dụ trong thư mục này. Schema chỉ kiểm tra dữ liệu khi service gọi validator.
Khi nạp các schema, đăng ký chúng theo `$id` từ file local để resolve `$ref`;
địa chỉ `.invalid` chỉ là ID, không phải URL tải file.

## State và đầu ra mô hình

Kiểu Python nằm ở [engine/core.py](../../services/simulation-worker/engine/core.py).
`SimulationState` lưu thời gian ảo UTC, weather preset hiện tại, số đo thời tiết
gần nhất, nước trong lớp đất theo mm và khối lượng N/P/K nguyên tố theo gram.
`FarmConfig` là bản chụp cấu hình của phiên. F3 giữ riêng ID, lifecycle, sequence,
RNG theo seed và tập command ID đã xử lý.

F3 gọi `from_config` với độ sâu lớp đất và lượng NPK ban đầu từ bộ tham số của F2.
Cùng một bộ tham số phải được dùng để khởi tạo, tính ở mỗi tick và xuất số đo.
Độ ẩm ban đầu 30% với lớp đất giả định sâu 200 mm cho 60 mm nước lưu trong đất.
Giá trị weather ban đầu là `None` đến khi F1 có số đo đầu tiên.

Thứ tự mỗi tick là weather → soil → nutrients. F1 trả `WeatherReading` theo
[schema thời tiết](weather-reading.schema.json). F2 trả `SoilBalance` gồm lượng
nước cuối tick và lượng thoát trong tick, rồi dùng nó tính `NutrientStock`.
F3 ghi các kết quả bằng `with_updates` và tăng đồng hồ theo số giây **mô phỏng**.
Mưa 6 mm/giờ trong tick 1.800 giây tương đương 3 mm nước trước thất thoát.
Khi xuất telemetry, độ ẩm = nước (mm) / độ sâu đất (mm) × 100. NPK tính bằng
gram × 1.000 / khối lượng đất khô (kg) để ra mg/kg.

## Kiến trúc

Schema PostgreSQL tham chiếu và thứ tự Alembic nằm ở
[Database migrations](../../apps/api/migrations/README.md).

Worker không dùng PostgreSQL trong MVP. API ghi farm/config, run và command ban đầu;
Consumer ghi kết quả thực thi, telemetry và heartbeat. API gửi config snapshot trong
SIMULATION_START. Đây là quyết định thiết kế, không phải tính năng đã hiện thực.
F1 dựng shared/python/farmlab_shared/db (Base/session); F1/F2/F3 định nghĩa bảng
mình sở hữu tại đó. API và Consumer dùng chung package; F3 nối Docker build/import.
F2 sở hữu API publisher và engine core/types. F3 sở hữu topology, runtime và
hàng đợi serialize ticks/actions; F2 sở hữu áp dụng action trong mỗi lượt.

## REST API

ID farm, phiên, lệnh và bản tin dùng UUID string. Worker ID dùng tên cấu hình
như `worker_01`. Timestamp dùng UTC ISO 8601 có Z.

| Owner | Method | Path | Kết quả |
|---|---|---|---|
| F1 | POST, GET | /api/farms | 201 create; list phân trang |
| F1 | GET, PATCH | /api/farms/{farm_id} | Chặn sửa khi run running/paused hoặc pending |
| F2 | POST, GET | /api/simulations/{id}/actions | 202 queued sau publish confirm; GET phân trang |
| F3 | POST | /api/farms/{farm_id}/simulations | Tạo run + SIMULATION_START; 202 simulation_id/command_id |
| F3 | POST | /api/simulations/{id}/pause, /resume, /stop | 202 nhận lệnh, kết quả theo event |
| F3 | POST | /api/simulations/{id}/reset | Chỉ STOPPED, không pending; tạo run mới từ snapshot, 201 READY, giữ run cũ |
| F3 | POST | /api/simulations/{id}/start | Start run READY do Reset tạo; 202 |
| F1 | GET | /api/simulations/{id}/history | Sensor và commands, from/to UTC, limit/offset |
| F1 | GET | /api/farms/{farm_id}/simulations | Danh sách phiên cho bộ chọn lịch sử; mới nhất trước |
| F3 | GET | /api/workers | Online/offline, last_seen_at, assigned runs |
| F3 | WS | /ws/simulations/{id} | Telemetry/events đúng run |

List trả {items,total,limit,offset}. History trả
{simulation_id,sensor_readings,commands,limit,offset}; limit/offset áp dụng riêng
mỗi danh sách. Sensor sắp sequence tăng; commands theo created_at rồi command_id.
limit mặc định 100, tối đa 1000; offset >= 0.
Lỗi: {error:{code,message,details},request_id}. 404 không tồn tại; 409 sai
lifecycle/ID trùng khác payload; 422 input sai; 503 broker/Worker không sẵn sàng.
F1 schema Farm: name, area_m2 > 0, soil sandy/loam/clay, moisture 0..100,
weather sunny/cloudy/rainy/storm, speed_multiplier 1/60/360, random_seed nguyên >= 0.
Giữ cấu trúc field farm theo examples/farm-config.json (soil và simulation lồng nhau).
Không có DELETE, đổi speed trong run, CSV thật hay auto-irrigation trong MVP.

## Commands và lifecycle

Envelope: {command_id,simulation_id,type,payload,created_at}.
Client cấp UUID command_id cho mỗi thao tác và giữ nguyên khi retry; unique trong DB.
Trùng ID/cùng payload trả trạng thái hiện có; khác payload trả 409. Lifecycle
và actions cùng ghi simulation_commands (F2 model, F3 dùng cho lifecycle).

| Type | Payload | Owner |
|---|---|---|
| SIMULATION_START | {farm_id,farm_config,simulated_time}; snapshot đủ để khởi tạo state/RNG | F3 + F1 config |
| SIMULATION_PAUSE, SIMULATION_RESUME, SIMULATION_STOP | {} | F3 |
| IRRIGATE | {water_liters}, hữu hạn > 0 | F2 |
| FERTILIZE | {fertilizer_kg,n_percent,p2o5_percent,k2o_percent}; kg > 0, từng % 0..100, tổng <=100 | F2 |
| CHANGE_WEATHER | {weather}, một trong 4 presets | F2 + F1 model |

Phân bón dùng nhãn N–P2O5–K2O; F2 ghi hệ số quy đổi P/K nguyên tố trong config.
Validator nghiệp vụ kiểm tra số hữu hạn và tổng ba phần trăm phân bón ≤ 100.
JSON Schema kiểm tra từng trường, còn tổng là quy tắc liên trường.
Reset là thao tác API tạo run mới, không có command SIMULATION_RESET.
Advanced mới định nghĩa payload auto-irrigation/scenario.
State: READY → RUNNING → PAUSED → RUNNING; RUNNING/PAUSED → STOPPED.
API lưu pending_command_id, chặn lifecycle đồng thời; chỉ event xác nhận mới
chuyển trạng thái hoàn tất. Lỗi giải phóng pending và ghi failed.
Actions chỉ nhận khi RUNNING, không pending. API dùng transaction kiểm tra/gán run
để Start không đua với PATCH farm hoặc một Start khác. Reset dùng snapshot run cũ.

API lưu record trước publish; persistent message + publisher confirms. Publish lỗi
trả 503 và giữ trạng thái failed; retry cùng ID chỉ republish lỗi transport chưa có
kết quả terminal từ Worker. Worker dedup command_id. Outbox và bảo đảm mọi điểm
crash là Advanced; không tuyên bố exactly-once. Worker restart không tự resume run;
run bị gián đoạn cần người dùng kết thúc và tạo mới. Dedup Worker trong vòng đời
run còn sống; Consumer dùng unique event_id bền vững trong DB.

## Events, heartbeat và thứ tự

Telemetry giữ envelope hiện có: event_id,farm_id,simulation_id,worker_id,sequence,
simulated_time,sensors (9 chỉ số). Sequence tăng từ 1 theo run, dùng chung cho
telemetry/events của run. Reset tạo ID mới nên không tái sử dụng chuỗi cũ.
Event: {event_id,type,worker_id,simulation_id,sequence,occurred_at,payload}.
- ACTION_APPLIED: {command_id}.
- ACTION_FAILED: {command_id,code,message}.
- SIMULATION_STATUS_CHANGED: {command_id,status}.
- COMMAND_FAILED: {command_id,code,message}, dành cho lifecycle.
- WORKER_HEARTBEAT riêng: {event_id,type,worker_id,occurred_at,payload:{active_simulation_ids}};
  không có simulation_id/sequence của run.

F3 heartbeat mỗi 5s; offline sau 15s không nhận (đo theo thời điểm Consumer nhận).
Offline không giả lập thành STOPPED đã được Worker xác nhận. API cho phép finalize
run gián đoạn thành STOPPED với reason worker_lost sau timeout; không tự recovery.
Consumer bỏ update current state của run terminal; không phục hồi run cũ khi Worker
trở lại. Assignment chọn Worker online có ít run RUNNING/PAUSED và pending START
nhất, hòa chọn worker_id tăng; serialize transaction gán ownership.
Consumer dedup event_id; không để sequence cũ ghi đè current state. Telemetry đến
muộn vẫn có thể lưu history; command terminal không bị hạ lại queued.

## RabbitMQ và realtime

- farm.commands: durable direct exchange; queue durable farm.commands.<worker_id>,
  routing key worker_id. Không dùng competing queue cho các Worker stateful.
  START lấy Worker vừa được gán. Các lệnh sau lấy `worker_id` từ bản ghi phiên
  ở API. Ví dụ, phiên thuộc `worker_02` dùng key `worker_02` và đi vào queue
  `farm.commands.worker_02`. Client chỉ xác định phiên, không chọn Worker.
- farm.events: durable topic exchange; durable queue farm.events.persist bind #;
  telemetry/events/heartbeat gửi persistent.
  Routing key tương ứng là `telemetry`, `event.<type>` và `worker.heartbeat`.
- farm.realtime: fanout exchange; mỗi process API có queue exclusive auto-delete
  riêng để mọi process đều nhận update cho client của mình.
- Consumer commit DB → publish realtime có confirm → ack nguồn. Khi replay,
  dedup DB nhưng vẫn publish realtime; UI dedup event_id. Publish lỗi không ack sớm.
- Client/API offline có thể lỡ realtime; reconnect bù bằng REST history và trạng thái.
  Bổ sung GET /api/simulations/{id} (F3) trả status/pending/worker và latest sensors.
- Payload sai: reject không requeue vô hạn, log lỗi. DLQ/backoff nâng cao là Advanced.

## Kiểm chứng

Test đọc các ví dụ FARM/START, thời tiết, command, telemetry, event và heartbeat.
Schema cho REST history, run snapshot, error và các model vật lý thuộc phần
triển khai API/engine tiếp theo.
