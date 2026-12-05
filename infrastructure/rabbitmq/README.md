# RabbitMQ — F3

Topology triển khai theo [contracts MVP](../../shared/contracts/README.md):
farm.commands (direct, queue theo Worker), farm.events (topic, durable persistence queue),
farm.realtime (fanout, queue riêng từng process API).
F2 hiện thực publisher API; F3 tạo bindings, runtime transport, Consumer và bridge realtime.
Compose hiện chỉ khởi động broker; chưa có queue/binding implementation.


# RabbitMQ Command Routing — F3

## 1. Mục đích

Xây dựng hạ tầng định tuyến command từ API đến đúng Simulation Worker, phục vụ việc triển khai Publisher của F2.

## 2. Cấu hình RabbitMQ

- Exchange: `farm.commands`
- Exchange type: `direct`
- Durable: `true`
- Queue naming: `farm.commands.<worker_id>`
- Routing key: `<worker_id>`

| Worker | Queue | Routing key |
|---|---|---|
| worker_01 | farm.commands.worker_01 | worker_01 |
| worker_02 | farm.commands.worker_02 | worker_02 |

## 3. Các file hiện thực

- `shared/python/farmlab_shared/messaging/topology.py`: Khai báo Exchange, Queue và Binding.
- `infrastructure/rabbitmq/setup_topology.py`: Khởi tạo RabbitMQ Command Topology.
- `infrastructure/rabbitmq/test_routing.py`: Kiểm thử truyền bản tin đến đúng Worker.

## 4. Khởi tạo hệ thống

Chạy từ thư mục gốc của dự án bằng PowerShell:

```powershell
docker compose up -d

docker compose run --rm --no-deps `
  -v "${PWD}/shared/python:/shared-python:ro" `
  -v "${PWD}/infrastructure/rabbitmq:/rabbitmq-setup:ro" `
  -e PYTHONPATH=/shared-python `
  api python /rabbitmq-setup/setup_topology.py
```

## 5. Lệnh Start mẫu

Sử dụng file:

`shared/contracts/examples/simulation-start.json`

Publisher gửi bản tin vào exchange `farm.commands`, sử dụng Worker ID làm routing key.

## 6. Quy ước dành cho F2

- Sử dụng biến môi trường `AMQP_URL`.
- Publish vào `farm.commands`.
- Routing key lấy từ `worker_id` được gán cho phiên.
- Payload tuân theo Shared Contracts.
- Sử dụng persistent message, publisher confirms và mandatory publishing.
- Xử lý trường hợp bản tin không định tuyến được.
- Giữ nguyên `command_id` khi retry cùng một thao tác.

## 7. Kiểm thử

Chỉ chạy trên môi trường development khi các command queue rỗng, chưa có Worker consumer và không có Publisher khác đang gửi lệnh.

```powershell
docker compose run --rm --no-deps `
  -v "${PWD}/shared/python:/shared-python:ro" `
  -v "${PWD}/infrastructure/rabbitmq:/rabbitmq-setup:ro" `
  -v "${PWD}/shared/contracts:/shared/contracts:ro" `
  -e PYTHONPATH=/shared-python `
  api python /rabbitmq-setup/test_routing.py
```

Kết quả:

| Test case | Result |
|---|---|
| Topology initialization | PASS |
| Repeated initialization | PASS |
| Routing to worker_01 | PASS |
| Routing to worker_02 | PASS |
| Payload integrity | PASS |
| Test message cleanup | PASS |

Kết quả terminal:

`[SUCCESS] All routing tests passed`

Kiểm thử trên xác nhận khả năng định tuyến và tính toàn vẹn payload, chưa xác nhận validation bằng JSON Schema hoặc khả năng thực thi command của Worker.

## 8. Trạng thái

Command Topology đã được hiện thực và kiểm thử thành công, sẵn sàng để F2 phát triển Publisher.

Worker Runtime, Event Exchange và Realtime Exchange sẽ được hiện thực trong các bước tiếp theo của F3.