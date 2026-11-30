# RabbitMQ — F3

Compose mới khởi động broker; chưa khai báo exchange, queue hoặc binding.
Nhóm cần chốt topology tại đây trước khi hiện thực publisher/consumer:

- Command phải định tuyến theo Worker sở hữu run; không chia ngẫu nhiên lệnh
  cùng run qua một competing queue chung.
- Telemetry dùng durable queue; persistent messages; ack sau khi lưu DB.
- Command có `command_id`, telemetry có `event_id` và `sequence` để dedup.
- Chốt exchange, routing key, queue names và cách chuyển telemetry từ Consumer
  sang API ở hai process độc lập.
- Retry/DLQ và failover nâng cao bổ sung sau MVP.

Không mount definitions giả hoặc tự tạo topology khi contract chưa thống nhất.
