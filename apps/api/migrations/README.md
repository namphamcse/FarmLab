# Database migrations

F1 khởi tạo Alembic environment, Base/session và metadata wiring.
F1: farms; F2: simulation_commands; F3: simulation_runs, sensor_readings, worker_nodes.
Models định nghĩa một lần tại shared/python/farmlab_shared/db.
Chuỗi: 001_farms → 002_runs_workers_readings → 003_commands.
Nối revision/down_revision và kiểm tra một head; tên file theo số chưa đủ.
Chưa có migration thật trong scaffold. Checkpoint thuộc Advanced.
