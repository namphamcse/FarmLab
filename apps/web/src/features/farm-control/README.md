# F2 — Người 2

Đã hoàn thiện phần giao diện và client kết nối API cho F2:
- `types.ts`: Kiểu dữ liệu khớp `shared/contracts/command.schema.json` và ràng buộc `N + P₂O₅ + K₂O <= 100`.
- `api.ts`: HTTP client `POST` / `GET /api/simulations/{id}/actions` với `ActionClientError` theo chuẩn `{error, request_id}`.
- `hooks/use-simulation-actions.ts`: Quản lý trạng thái lệnh (`pending_publish`, `queued`, `applied`, `failed`), polling khi còn lệnh chờ và giữ nguyên `command_id` khi thử lại (`failure_source === "publish"`).
- `components/control-panel.tsx`: Hỗ trợ cả chế độ demo hiện tại (`FarmWorkspace`) lẫn chế độ kết nối backend (`simulationId`), cho phép nhập N–P₂O₅–K₂O tùy chỉnh và không báo thành công trước khi Worker xác nhận `applied`.
