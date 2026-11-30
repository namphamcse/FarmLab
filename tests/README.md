# Test locations

Chưa có test implementation hoặc fake test pass trong scaffold.

- `unit/f1/`: farm validation, weather ranges, night light, deterministic seed, clock.
- `unit/f2/`: water balance, NPK conversion, action application và dedup.
- `unit/f3/`: lifecycle transitions, assignment, telemetry dedup.
- `integration/`: API/DB, routing đúng Worker, persistence trước ack, realtime.
- `e2e/`: create farm → start → telemetry → irrigate/fertilize → history;
  chạy nhiều farm trên hai Worker và fault isolation.

Owner từng feature bổ sung test cùng implementation. Cài dependency service
liên quan và `requirements-dev.txt` trước khi chạy `python -m pytest`.
Chưa có test nên pytest hiện sẽ báo no tests collected (exit 5).
Playwright chỉ bổ sung nếu nhóm chọn dùng cho E2E.
