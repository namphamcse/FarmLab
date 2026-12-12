"use client";

import { Icon, type IconName } from "@/components/icon";
import { type Farm, statusLabels } from "@/lib/demo-data";
import { VIETNAM_TIME_LABEL, VIETNAM_TIME_ZONE } from "@/lib/vietnam-time";
import { useWorkers } from "../hooks/use-workers";
import type { ApiRunStatus } from "../types";

const apiRunBadgeClass: Record<ApiRunStatus, string> = {
  READY: "ready",
  RUNNING: "running",
  PAUSED: "paused",
  STOPPED: "stopped",
};

const apiRunLabels: Record<ApiRunStatus, string> = {
  READY: "Sẵn sàng",
  RUNNING: "Đang chạy",
  PAUSED: "Tạm dừng",
  STOPPED: "Đã dừng",
};

export function WorkerView({
  farms,
  onSelectSimulation,
  demo = false,
}: {
  farms: Farm[];
  onSelectSimulation?: (simulationId: string, farmId: string) => void;
  demo?: boolean;
}) {
  const { workers, isLive, error, loading, refresh } = useWorkers({
    pollIntervalMs: 5000,
    enabled: !demo,
  });

  return (
    <div className="control-stack">
      {demo ? (
        <>
          <div className="notice">
            <Icon name="info" size={18} />
            <span>
              Trạng thái Worker là dữ liệu demo. Chưa kết nối heartbeat hoặc hệ
              thống giám sát.
            </span>
          </div>
          <div className="worker-grid">
            {["worker_01", "worker_02"].map((worker, index) => {
              const assigned = farms.filter(
                (farm) =>
                  farm.worker === worker &&
                  (farm.status === "running" || farm.status === "paused"),
              );
              return (
                <section key={worker} className="panel worker-card">
                  <div className="panel-heading">
                    <span className="sensor-icon green">
                      <Icon name="server" size={25} />
                    </span>
                    <span className="badge running">
                      <i />
                      Online · demo
                    </span>
                  </div>
                  <h2 className="mono">{worker}</h2>
                  <p className="muted">Simulation Worker {index + 1}</p>
                  <div className="worker-stats">
                    <span>
                      <small>Phiên đang gán</small>
                      <strong>{assigned.length}</strong>
                    </span>
                    <span>
                      <small>Chế độ</small>
                      <strong>Độc lập</strong>
                    </span>
                  </div>
                  <div className="worker-farms">
                    <h3>Nông trại phụ trách</h3>
                    {assigned.length ? (
                      assigned.map((farm) => (
                        <div className="worker-farm" key={farm.id}>
                          <span>
                            <Icon name="leaf" size={16} />
                            {farm.name}
                          </span>
                          <span className={`badge ${farm.status}`}>
                            {statusLabels[farm.status]}
                          </span>
                        </div>
                      ))
                    ) : (
                      <p className="muted">Chưa có nông trại được gán.</p>
                    )}
                  </div>
                </section>
              );
            })}
          </div>
        </>
      ) : !isLive ? (
        <div className="notice" role={error ? "alert" : "status"}>
          <Icon name="info" size={18} />
          <span>{error ?? "Đang tải trạng thái Worker…"}</span>
          {error && (
            <button
              type="button"
              className="button secondary small-button"
              disabled={loading}
              onClick={() => void refresh()}
            >
              Thử lại
            </button>
          )}
        </div>
      ) : (
        <>
          {error && <p className="notice warning" role="alert">{error}</p>}
          <div className="notice">
            <Icon name="check" size={18} />
            <div className="flex flex-wrap items-center justify-between gap-2 full">
              <span>
                Đang hiển thị trạng thái Worker trực tiếp từ{" "}
                <code>GET /api/workers</code> (ngưỡng Offline: 15 giây).
              </span>
              <button
                type="button"
                className="button secondary small-button"
                disabled={loading}
                onClick={() => void refresh()}
              >
                <Icon name="clock" size={14} />
                {loading ? "Đang cập nhật..." : "Làm mới"}
              </button>
            </div>
          </div>

          {workers.length === 0 ? (
            <section className="panel">
              <div className="empty-state">
                <Icon name="server" size={28} />
                <h3>Chưa ghi nhận Worker nào</h3>
                <p>
                  Khởi động <code>worker-1</code> / <code>worker-2</code> và{" "}
                  <code>telemetry-consumer</code> để nhận bản tin{" "}
                  <code>WORKER_HEARTBEAT</code>.
                </p>
              </div>
            </section>
          ) : (
            <div className="worker-grid">
              {workers.map((worker, index) => (
                <section key={worker.worker_id} className="panel worker-card">
                  <div className="panel-heading">
                    <span
                      className={`sensor-icon ${worker.online ? "green" : "orange"}`}
                    >
                      <Icon name="server" size={25} />
                    </span>
                    <span
                      className={`badge ${worker.online ? "running" : "stopped"}`}
                    >
                      <i />
                      {worker.online ? "Online" : "Offline"}
                    </span>
                  </div>
                  <h2 className="mono">{worker.worker_id}</h2>
                  <p className="muted">
                    Simulation Worker {index + 1} · Heartbeat gần nhất (
                    {VIETNAM_TIME_LABEL}):{" "}
                    {worker.last_seen_at
                      ? new Date(worker.last_seen_at).toLocaleTimeString(
                          "vi-VN",
                          { hourCycle: "h23", timeZone: VIETNAM_TIME_ZONE },
                        )
                      : "—"}
                  </p>
                  <div className="worker-stats">
                    <span>
                      <small>Phiên đang gán</small>
                      <strong>{worker.run_count}</strong>
                    </span>
                    <span>
                      <small>Trạng thái</small>
                      <strong>{worker.status}</strong>
                    </span>
                  </div>
                  <div className="worker-farms">
                    <h3>Danh sách phiên phụ trách</h3>
                    {worker.runs.length ? (
                      worker.runs.map((run) => (
                        <div className="worker-farm" key={run.simulation_id}>
                          <span>
                            <Icon name="leaf" size={16} />
                            {onSelectSimulation ? (
                              <button
                                type="button"
                                className="underline text-left"
                                onClick={() =>
                                  onSelectSimulation(run.simulation_id, run.farm_id)
                                }
                              >
                                {run.farm_name || "Farm"} (
                                {run.simulation_id.slice(0, 8)}…)
                              </button>
                            ) : (
                              <>
                                {run.farm_name || "Farm"}{" "}
                                <small className="mono muted">
                                  ({run.simulation_id.slice(0, 8)}…)
                                </small>
                              </>
                            )}
                          </span>
                          <span className={`badge ${apiRunBadgeClass[run.status]}`}>
                            {apiRunLabels[run.status]}
                          </span>
                        </div>
                      ))
                    ) : (
                      <p className="muted">Chưa có phiên nào đang mở.</p>
                    )}
                  </div>
                </section>
              ))}
            </div>
          )}
        </>
      )}

      <section className="panel architecture-panel">
        <h2>Luồng xử lý phân tán</h2>
        <p className="muted">Mô hình kết nối dự kiến của Virtual Farm Lab</p>
        <div className="architecture-flow">
          {[
            { icon: "grid", title: "Giao diện", sub: "Next.js" },
            { icon: "sliders", title: "API Gateway", sub: "FastAPI" },
            { icon: "server", title: "Message Broker", sub: "RabbitMQ" },
            { icon: "leaf", title: "Workers", sub: "Simulation engine" },
          ].map((item) => (
            <div key={item.title}>
              <Icon name={item.icon as IconName} size={24} />
              <strong>{item.title}</strong>
              <span>{item.sub}</span>
            </div>
          ))}
        </div>
        <p className="form-note">
          Mỗi phiên được gán cho một Worker. Telemetry Consumer sẽ lưu kết quả
          và chuyển cập nhật đến dashboard.
        </p>
      </section>
    </div>
  );
}
