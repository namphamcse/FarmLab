# F3 — Người 3

Đã có lifecycle UI, sensor cards/chart mẫu, lịch sử có lọc/xuất CSV và Worker monitor.
Các component theo feature nằm trong `components/`; shell/lifecycle demo ở
`components/farm-workspace.tsx`. Chart dùng fixture cố định, không có realtime.
TODO: HTTP calls trong `api.ts`, type theo shared contracts, WebSocket subscriptions,
trạng thái mất kết nối, lịch sử và heartbeat thật.
