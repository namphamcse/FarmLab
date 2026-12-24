# Hướng dẫn triển khai Virtual Farm Lab 2-VM Độc lập (Active-Active — Phương án C)

Tài liệu này mô tả kiến trúc **Phương án C (Shared-Nothing / Active-Active)** trên nhánh `feat/cloud-2vm-deploy`. Cả **VM1** và **VM2** đều chạy **full stack độc lập** từ cùng một file compose đối xứng (`deploy/node/docker-compose.node.yml`), nên **1 VM bị hư thì VM còn lại vẫn chạy 100% chức năng** (Web, API, DB, RabbitMQ, Consumer, Workers, WebSocket).

> File `docker-compose.yml` ở thư mục gốc cho dev single-machine trên nhánh `main` được giữ nguyên không thay đổi.

## 1. Kiến trúc 2-VM Active-Active (Phương án C)

| Máy ảo | Services chạy nội bộ | Port expose ra ngoài | Khi VM kia chết |
|---|---|---|---|
| **VM1** (`NODE_ID=vm1`) | `postgres`, `rabbitmq`, `api`, `web`, `telemetry-consumer`, `worker_01`, `worker_02` | `8000` (API/WS), `3000` (Web). **Chặn** `5432`, `5672`, `15672` (chỉ `127.0.0.1`) | **VM1 vẫn chạy 100%** không phụ thuộc VM2 |
| **VM2** (`NODE_ID=vm2`) | `postgres`, `rabbitmq`, `api`, `web`, `telemetry-consumer`, `worker_03`, `worker_04` | `8000` (API/WS), `3000` (Web). **Chặn** `5432`, `5672`, `15672` (chỉ `127.0.0.1`) | **VM2 vẫn chạy 100%** không phụ thuộc VM1 |

**Đánh đổi (Trade-off) cần nắm rõ khi báo cáo:**
- **Ưu điểm:** Không có Single Point of Failure (SPOF) giữa 2 VM. Chết VM1 hoặc VM2, VM còn lại vẫn phục vụ đầy đủ API, Web, mô phỏng, lưu lịch sử và WebSocket. Không cần VM3 để đạt quorum.
- **Giới hạn:** Hai VM dùng **2 PostgreSQL và 2 RabbitMQ tách biệt**, nên dữ liệu farm/run tạo trên VM1 **không tự động đồng bộ** sang VM2. (Nếu cần 1 nguồn state duy nhất chịu lỗi 1 VM, cần nâng cấp lên 3-VM HA với Patroni/etcd + RabbitMQ Quorum Queues hoặc dùng Managed DB/MQ.)

## 2. Firewall / Security Group (cho cả VM1 và VM2)

- **Inbound cho phép:**
  - `TCP 22` (SSH từ IP quản trị)
  - `TCP 3000` (Web) và `TCP 8000` (API/WS) từ người dùng hoặc từ Nginx Load Balancer
- **Inbound CHẶN hoàn toàn (chỉ bind `127.0.0.1` trong compose):**
  - `5432` (PostgreSQL)
  - `5672` (RabbitMQ AMQP)
  - `15672` (RabbitMQ Management — xem qua SSH tunnel: `ssh -L 15672:127.0.0.1:15672 ubuntu@<VM_PUBLIC_IP>`)

## 3. Đồng bộ thời gian (`chrony` NTP)

```bash
sudo apt-get update && sudo apt-get install -y chrony
sudo systemctl enable --now chrony
chronyc tracking
```

## 4. Triển khai từng bước

### Trên VM1
```bash
cp deploy/node/.env.vm1.example deploy/node/.env.vm1
# Cập nhật mật khẩu, NEXT_PUBLIC_API_URL, NEXT_PUBLIC_WS_URL, CORS_ORIGINS
nano deploy/node/.env.vm1

docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml config --quiet
docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml up -d --wait postgres rabbitmq
docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml run --rm --no-deps --build api python -m alembic upgrade head
docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml up -d --build
docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml ps
```

### Trên VM2
```bash
cp deploy/node/.env.vm2.example deploy/node/.env.vm2
# Cập nhật mật khẩu, NEXT_PUBLIC_API_URL, NEXT_PUBLIC_WS_URL, CORS_ORIGINS
nano deploy/node/.env.vm2

docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml config --quiet
docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml up -d --wait postgres rabbitmq
docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml run --rm --no-deps --build api python -m alembic upgrade head
docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml up -d --build
docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml ps
```

### (Tùy chọn) Nginx Failover / Load Balancer phía trước
Dùng [nginx.conf](../deploy/lb/nginx.conf) và [docker-compose.lb.yml](../deploy/lb/docker-compose.lb.yml) (thay `<VM1_IP>` và `<VM2_IP>`).
Nginx dùng `ip_hash` để giữ người dùng cố định trên 1 node (vì DB độc lập) và `max_fails=2 fail_timeout=5s` + `proxy_next_upstream` để tự chuyển hướng sang VM còn sống khi 1 VM chết.

> Nếu truy cập qua Nginx LB, đặt `NEXT_PUBLIC_API_URL=http://<LB_HOST>` và `NEXT_PUBLIC_WS_URL=ws://<LB_HOST>` trong cả `.env.vm1` và `.env.vm2`.

## 5. Kiểm thử chịu lỗi 2 chiều & 6 kịch bản Cloud (T1–T6)

Script kiểm thử: `scripts/cloud_tests/verify_cloud_2vm.py` (cần `httpx` và `websockets`).

```bash
# 1) Test độc lập trên VM1
python scripts/cloud_tests/verify_cloud_2vm.py --api-url http://<VM1_HOST>:8000 --tests T1 T3 T5 T6

# 2) Test độc lập trên VM2
python scripts/cloud_tests/verify_cloud_2vm.py --api-url http://<VM2_HOST>:8000 --tests T1 T3 T5 T6

# 3) Demo VM1 chết -> VM2 vẫn sống 100%
#    Tắt toàn bộ VM1 (hoặc `docker compose ... down`), sau đó chạy lại trên VM2:
python scripts/cloud_tests/verify_cloud_2vm.py --api-url http://<VM2_HOST>:8000 --tests T1 T3 T5 T6

# 4) Demo T2 (dừng 1 worker nội bộ trên VM2, sweeper 5s/15s đánh dấu STOPPED worker_lost)
python scripts/cloud_tests/verify_cloud_2vm.py \
  --api-url http://<VM2_HOST>:8000 \
  --tests T2 \
  --target-service worker-2 \
  --target-worker-id worker_04 \
  --stop-worker-cmd "docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml stop {service}" \
  --start-worker-cmd "docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml start {service}"

# 5) Demo T4 (dừng RabbitMQ ngắn hạn trên VM1 để kiểm tra 2-Phase Tx1-Tx2 -> HTTP 503)
python scripts/cloud_tests/verify_cloud_2vm.py \
  --api-url http://<VM1_HOST>:8000 \
  --tests T4 \
  --stop-broker-cmd "docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml stop rabbitmq" \
  --start-broker-cmd "docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml start rabbitmq"
```

## 6. Chaos Testing với `tc netem`

```bash
./scripts/cloud_tests/chaos_helpers.sh delay eth0 150 40
./scripts/cloud_tests/chaos_helpers.sh loss eth0 10
./scripts/cloud_tests/chaos_helpers.sh clear eth0
```

## 7. Sai lệch code vs tài liệu / slide đã phát hiện

| Hạng mục | Tài liệu / Slide / Prompt | Thực tế trong code |
|---|---|---|
| `reference_et_mm_h` | `services/simulation-worker/config/README.md:30` và `HANDOFF_F2.md:50` ghi **`0.18 mm/h`** | `services/simulation-worker/config/parameters.py:74` dùng **`0.55 mm/h`** (~3.06× cao hơn) |
| `loam` `bulk_density_kg_m3` | Cần đối chiếu nếu slide ghi `1350`/`1400 kg/m³` | `parameters.py:42` và `config/README.md:25` đều là **`1300.0 kg/m³`** |
| Biến môi trường heartbeat | Prompt nhắc `HEARTBEAT_INTERVAL` | `services/simulation-worker/runtime/config.py:23` đọc **`HEARTBEAT_INTERVAL_SECONDS`** (mặc định `5.0`) |
| Trạng thái README RabbitMQ | `infrastructure/rabbitmq/README.md:7` còn ghi chú cũ *"chưa có queue/binding implementation"* | API, Worker, Consumer đều đã tự khai báo topology idempotent |
