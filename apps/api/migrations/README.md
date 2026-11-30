# Database migrations

Chưa khởi tạo Alembic environment vì SQLAlchemy Base/model chưa được hiện thực.
F3 thêm `alembic.ini`, `env.py` và metadata wiring sau khi chốt database layer.
F1 sở hữu bảng `farms`; F2 sở hữu `simulation_commands`; F3 sở hữu
`simulation_runs`, `sensor_readings`, `worker_nodes`.

Đặt migration thật trong `versions/`. Thống nhất chuỗi revision để tránh nhiều
head khi merge. Checkpoint thuộc Advanced, chưa tạo bảng ở scaffold.
