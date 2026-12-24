# Hướng dẫn cấu hình Azure 3-VM (Chỉnh VM1/VM2 cũ + Tạo VM3 State Plane)

Tài liệu này hướng dẫn chuyển **VM1 & VM2 đã tạo trước đó** sang mô hình **3-VM phân tán thật**:
- **VM3 (`farmlab-vm3` — State Plane):** `postgres:16-alpine` + `rabbitmq:4-management-alpine` (dùng chung cho cả cụm).
- **VM1 (`farmlab-vm1` — App + Compute Node 1):** `api` + `web` + `telemetry-consumer` + `worker_01` + `worker_02`.
- **VM2 (`farmlab-vm2` — App + Compute Node 2):** `api` + `web` + `telemetry-consumer` + `worker_03` + `worker_04`.
- **1 link duy nhất (tùy chọn, khuyên dùng để gửi bạn bè):** Cloudflare Tunnel chạy `cloudflared` trên **cả VM1 & VM2**.

---

## Phần 1 — Tạo & cấu hình **VM3** (State Plane)

1. Vào **Azure Portal → Virtual machines → Create → Azure virtual machine**:
   - **Name:** `farmlab-vm3`
   - **Region:** **giống hệt** Region của VM1 & VM2
   - **Image:** Ubuntu Server 24.04 LTS
   - **Size:** tối thiểu `B1s` / `B2s` (RAM ≥ 2 GB để chạy Postgres + RabbitMQ mượt)
   - **Authentication type:** Password (`azureuser` + mật khẩu của bạn)
   - **Networking → Virtual network:** **BẮT BUỘC chọn CÙNG VNet & Subnet** với VM1 & VM2 (để dùng IP private nội bộ).
2. Ghi lại **Private IP** của VM1, VM2, VM3 (xem trong **Overview** của từng VM, ví dụ `172.16.0.4`, `172.16.0.5`, `172.16.0.6`).
3. **Inbound port rules trên VM3 (NSG):**
   - `TCP 22` — Source: **`My IP address`** (SSH quản trị)
   - `TCP 5432` — Source: **IP Addresses** = `<VM1_PRIVATE_IP>/32,<VM2_PRIVATE_IP>/32` (PostgreSQL nội bộ)
   - `TCP 5672` — Source: **IP Addresses** = `<VM1_PRIVATE_IP>/32,<VM2_PRIVATE_IP>/32` (RabbitMQ AMQP nội bộ)
   - `TCP 15672` — Source: **IP Addresses** = `<VM1_PRIVATE_IP>/32,<VM2_PRIVATE_IP>/32` (để API trên VM1/VM2 đọc backlog queue cho `/lab`)
   - **KHÔNG mở** `5432`, `5672`, `15672` ra `Any` / internet!
4. SSH vào **VM3**, cài Docker + `chrony`, clone repo và bật State Plane:
   ```bash
   sudo apt-get update && sudo apt-get install -y git chrony ca-certificates curl
   sudo systemctl enable --now chrony
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER && newgrp docker

   git clone -b feat/cloud-2vm-deploy https://github.com/namphamcse/FarmLab.git ~/FarmLab
   cd ~/FarmLab
   cp deploy/3vm/.env.state.example deploy/3vm/.env.state
   nano deploy/3vm/.env.state
   # Sửa VM3_PRIVATE_IP, POSTGRES_PASSWORD, RABBITMQ_DEFAULT_PASS

   docker compose --env-file deploy/3vm/.env.state -f deploy/3vm/docker-compose.state.yml up -d --wait
   docker compose --env-file deploy/3vm/.env.state -f deploy/3vm/docker-compose.state.yml ps
   ```

---

## Phần 2 — Chỉnh lại **VM1 và VM2 cũ** cho phù hợp

### 2.1. Chỉnh Azure NSG (trên cả VM1 và VM2)
- `TCP 22` — Source: **`My IP address`** (hoặc `Any` nếu hay đổi Wi-Fi)
- `TCP 3000` — Source: **`Any`** (nếu muốn gửi trực tiếp link `http://<IP_VM>:3000` cho bạn bè vào test)
- `TCP 8000` — Source: **`Any`** (API & WebSocket — bắt buộc mở `Any` nếu bạn bè truy cập từ máy khác)
- Xoá rule `5672` (`allow-rabbitmq-vm2`) cũ trên VM1 nếu còn.

### 2.2. Dừng stack 2-VM cũ trên cả VM1 & VM2
```bash
cd ~/FarmLab
# Trên VM1:
docker compose --env-file deploy/node/.env.vm1 -f deploy/node/docker-compose.node.yml down
# Trên VM2:
docker compose --env-file deploy/node/.env.vm2 -f deploy/node/docker-compose.node.yml down
```
*(Nếu còn container stack gốc `virtual-farm-lab-*`, chạy thêm `docker compose down`.)*

### 2.3. Kéo code mới & khởi động trên **VM1**
```bash
cd ~/FarmLab
git pull
cp deploy/3vm/.env.vm1.example deploy/3vm/.env.vm1
nano deploy/3vm/.env.vm1
# Sửa:
#   VM3_PRIVATE_IP=<IP_PRIVATE_VM3>
#   POSTGRES_PASSWORD=<trùng VM3>
#   RABBITMQ_PASS=<trùng VM3>
#   NEXT_PUBLIC_API_URL=http://<IP_PUBLIC_VM1>:8000
#   NEXT_PUBLIC_WS_URL=ws://<IP_PUBLIC_VM1>:8000
#   CORS_ORIGINS=http://<IP_PUBLIC_VM1>:3000,http://localhost:3000
#   ALLOWED_DEV_ORIGINS=<IP_PUBLIC_VM1>

# Chạy migration DB trên VM3 (chỉ cần chạy 1 lần từ VM1!)
docker compose --env-file deploy/3vm/.env.vm1 -f deploy/3vm/docker-compose.app.yml run --rm --no-deps --build api python -m alembic upgrade head

# Bật toàn bộ service VM1 (api, web, telemetry-consumer, worker_01, worker_02)
docker compose --env-file deploy/3vm/.env.vm1 -f deploy/3vm/docker-compose.app.yml up -d --build
docker compose --env-file deploy/3vm/.env.vm1 -f deploy/3vm/docker-compose.app.yml ps
```

### 2.4. Kéo code mới & khởi động trên **VM2**
```bash
cd ~/FarmLab
git pull
cp deploy/3vm/.env.vm2.example deploy/3vm/.env.vm2
nano deploy/3vm/.env.vm2
# Sửa tương tự VM1, nhưng thay <IP_PUBLIC_VM1> bằng <IP_PUBLIC_VM2>
# (KHÔNG cần chạy alembic upgrade head nữa vì VM1 đã chạy lên VM3 rồi!)

docker compose --env-file deploy/3vm/.env.vm2 -f deploy/3vm/docker-compose.app.yml up -d --build
docker compose --env-file deploy/3vm/.env.vm2 -f deploy/3vm/docker-compose.app.yml ps
```

### 2.5. Xác nhận 4 worker cùng online trên 1 dashboard
Mở `http://<IP_PUBLIC_VM1>:3000/lab` (hoặc `http://<IP_PUBLIC_VM2>:3000/lab`):
- Bạn sẽ thấy **4/4 Workers Online**: `worker_01`, `worker_02` (từ VM1) và `worker_03`, `worker_04` (từ VM2)!

---

## Phần 3 — Cho bạn bè truy cập chung từ máy khác (và tùy chọn 1 link HTTPS duy nhất)

### Cách A — Chia sẻ trực tiếp link IP (nhanh nhất, 0 setup thêm)
- Đảm bảo NSG của VM1/VM2 đã để **`Source = Any`** cho cổng `3000` và `8000`.
- Gửi bạn của bạn link **`http://<IP_PUBLIC_VM1>:3000`** (hoặc `/lab`).
- Code đã sửa sẵn `newCommandId()` (không lỗi `crypto.randomUUID()` trên HTTP) và `ALLOWED_DEV_ORIGINS` (không bị Next.js 16 chặn HMR JS).

### Cách B — 1 link HTTPS duy nhất kiểu Google (Cloudflare Tunnel — miễn phí, chịu lỗi VM1 chết)
1. Tạo 1 Tunnel trong **Cloudflare Zero Trust → Networks → Tunnels** (cần 1 domain trỏ Cloudflare).
2. Copy token và chạy `cloudflared` **trên cả VM1 và VM2** (2 connector dự phòng nhau — VM1 chết, Cloudflare tự đẩy traffic sang VM2).
3. Cấu hình Public Hostnames:
   - `farm.yourdomain.com` → `http://127.0.0.1:3000`
   - `api-farm.yourdomain.com` → `http://127.0.0.1:8000`
4. Cập nhật `.env.vm1` và `.env.vm2`:
   ```env
   NEXT_PUBLIC_API_URL=https://api-farm.yourdomain.com
   NEXT_PUBLIC_WS_URL=wss://api-farm.yourdomain.com
   CORS_ORIGINS=https://farm.yourdomain.com
   ALLOWED_DEV_ORIGINS=farm.yourdomain.com
   ```
   Sau đó rebuild `api` & `web`: `docker compose ... up -d --build api web`.
