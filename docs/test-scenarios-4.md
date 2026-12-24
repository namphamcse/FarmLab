# Tài liệu 4 Kịch bản Kiểm thử Hệ phân tán (Virtual Farm Lab 3-VM)

Tất cả kịch bản đều theo dõi trực tiếp tại trang **`/lab`** (`http://<IP_VM>:3000/lab`), tự động làm mới mỗi 2 giây.

---

## Kịch bản 1 — T1: Chạy 100 vườn đồng thời & Cân bằng tải 4 Worker

- **Mục tiêu:** Chứng minh `WorkerScheduler` chia đều tải qua **cả 4 worker trên 2 máy ảo** (`worker_01`, `worker_02` ở VM1 và `worker_03`, `worker_04` ở VM2), không lẫn `sequence` giữa các phiên.
- **Cách thực hiện:**
  1. Mở `/lab` → xác nhận **Workers Online = 4 / 4**.
  2. Chọn **100 vườn** → bấm **“Chạy 100 vườn cùng lúc”**.
  3. Quan sát bảng 4 worker tăng đều lên khoảng **~25 phiên/worker**.
  4. Mở 1 phiên bất kỳ trong Workspace/History để kiểm tra số đo cập nhật liên tục, `sequence` tăng dần.
- **Kết quả mong đợi (PASS):**
  - `100/100` phiên chuyển `RUNNING`.
  - Độ lệch tải giữa 4 worker ≤ 1 phiên.
  - Cả 2 tab trình duyệt (mở ở máy bạn và máy bạn của bạn) hiển thị **cùng số lượng phiên**.

---

## Kịch bản 2 — T2: Worker chết thật & Auto-Failover từ Checkpoint

- **Mục tiêu:** Chứng minh khi 1 worker gặp sự cố thật (mất heartbeat quá 15s), `WorkerOfflineSweeper` phát hiện `worker_lost` **và tự động chuyển các phiên đang chạy sang worker còn sống ở VM kia** (khôi phục từ bản ghi telemetry mới nhất trong PostgreSQL trên VM3).
- **Cách thực hiện:**
  1. Đang có phiên chạy trên **`worker_01`** (VM1).
  2. SSH vào **VM1**, dừng thật container `worker-1`:
     ```bash
     cd ~/FarmLab
     docker compose --env-file deploy/3vm/.env.vm1 -f deploy/3vm/docker-compose.app.yml stop worker-1
     ```
  3. Quay lại `/lab`, chờ **~15–20 giây**:
     - Card `worker_01` chuyển sang **OFFLINE** (màu đỏ).
     - Bảng **Lịch sử Auto-Failover** hiển thị phiên cũ trên `worker_01` chuyển `STOPPED (worker_lost)`, và **phiên mới tự tạo & `RUNNING` trên `worker_02` / `worker_03` / `worker_04`**.
     - Mở phiên mới để xác nhận độ ẩm đất & NPK **tiếp nối từ trạng thái gần nhất** (không reset về 0).
  4. Bật lại `worker-1` sau khi demo:
     ```bash
     docker compose --env-file deploy/3vm/.env.vm1 -f deploy/3vm/docker-compose.app.yml start worker-1
     ```
- **Kết quả mong đợi (PASS):**
  - Không còn phiên `RUNNING` nào bị treo mãi trên worker đã chết.
  - Phát hiện lỗi trong khoảng `15s – 20s` (5s sweep interval / 15s threshold).
  - Các worker khỏe mạnh tiếp tục tick bình thường và nhận tải failover.

---

## Kịch bản 3 — T9: Tắt Consumer thật 30s & Phục hồi Backlog (Durability)

- **Mục tiêu:** Chứng minh **worker và broker hoàn toàn tách rời (decoupled)** khỏi tầng ghi DB; khi mất Consumer tạm thời, hàng đợi durable `farm.events.persist` giữ toàn bộ bản tin không mất, bật lại là xả sạch không trùng `event_id`.
- **Cách thực hiện:**
  1. Đang chạy **100 vườn** (hoặc 50 vườn) từ T1.
  2. Dừng thật `telemetry-consumer` trên **cả VM1 và VM2**:
     ```bash
     # Trên VM1:
     docker compose --env-file deploy/3vm/.env.vm1 -f deploy/3vm/docker-compose.app.yml stop telemetry-consumer
     # Trên VM2:
     docker compose --env-file deploy/3vm/.env.vm2 -f deploy/3vm/docker-compose.app.yml stop telemetry-consumer
     ```
  3. Quan sát mục **T9 — Giám sát Backlog Queue `farm.events.persist`** trên `/lab` trong ~30 giây:
     - `Consumers đang nối` = **`0`**.
     - `Messages tổng` và `Ready` tăng liên tục (với 100 vườn / tick 2s ≈ **~1.500 bản tin** sau 30 giây).
     - Các worker vẫn chạy khỏe mạnh, không lỗi.
  4. Bật lại `telemetry-consumer` trên cả VM1 & VM2:
     ```bash
     docker compose --env-file deploy/3vm/.env.vm1 -f deploy/3vm/docker-compose.app.yml start telemetry-consumer
     docker compose --env-file deploy/3vm/.env.vm2 -f deploy/3vm/docker-compose.app.yml start telemetry-consumer
     ```
  5. Chờ vài giây quan sát `Messages` và `Ready` xả nhanh về **`0`**, `Consumers đang nối` = **`2`**.
- **Kết quả mong đợi (PASS):**
  - Không mất bản tin trong thời gian Consumer dừng.
  - Không trùng lặp `event_id` trong PostgreSQL (`worker_events` deduplicate bằng `INSERT ... ON CONFLICT DO NOTHING`).
  - WebSocket tự tiếp tục nhận dữ liệu mới nhất đúng thứ tự `sequence`.

---

## Kịch bản 4 — Tắt thật VM1 → VM2 lên thay (Node Failover)

- **Mục tiêu:** Chứng minh khi **cả máy ảo VM1** gặp sự cố (tắt máy/mất điện), hệ thống **không sập**: người dùng chuyển sang **VM2** (hoặc tự động nếu dùng Cloudflare Tunnel) vẫn truy cập đúng dữ liệu và các phiên trên VM1 được **Auto-Failover sang `worker_03` / `worker_04` trên VM2**.
- **Cách thực hiện:**
  1. Đang mở dashboard `/lab` (thấy đủ 4 worker, 10–100 vườn đang chạy trên cả VM1 & VM2).
  2. Vào **Azure Portal → chọn `farmlab-vm1` → bấm Stop**.
  3. Mở **`http://<IP_PUBLIC_VM2>:3000/lab`** (hoặc F5 link duy nhất nếu đã gắn Cloudflare Tunnel):
     - Web, API, DB (trên VM3) vẫn sống bình thường, **dữ liệu farm & lịch sử còn nguyên 100%**.
     - Sau ~15–20 giây: `worker_01` và `worker_02` chuyển **OFFLINE**.
     - Toàn bộ phiên cũ trên VM1 được **Auto-Failover sang `worker_03` và `worker_04` trên VM2** và tiếp tục chạy!
  4. Bạn của bạn truy cập từ máy khác vẫn tạo farm mới, tưới/bón phân và xem lịch sử bình thường.
  5. Bật lại `farmlab-vm1` trên Azure Portal sau khi demo.
- **Lưu ý giới hạn (nêu trong báo cáo):**
  - VM3 (PostgreSQL + RabbitMQ) cần HA Quorum 3 node (Patroni/etcd + RabbitMQ Quorum Queues) nếu muốn chịu lỗi luôn cả khi chính VM3 chết.
