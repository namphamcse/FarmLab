# RabbitMQ — F3

Topology triển khai theo [contracts MVP](../../shared/contracts/README.md):
farm.commands (direct, queue theo Worker), farm.events (topic, durable persistence queue),
farm.realtime (fanout, queue riêng từng process API).
F2 hiện thực publisher API; F3 tạo bindings, runtime transport, Consumer và bridge realtime.
Compose hiện chỉ khởi động broker; chưa có queue/binding implementation.
