"use client";

import { Icon, type IconName } from "@/components/icon";
import { ControlPanel } from "@/features/farm-control/components/control-panel";
import type { RunStatus } from "@/lib/demo-data";
import type { WsConnectionState } from "@/lib/websocket";
import { useSimulation } from "../hooks/use-simulation";
import type { ApiRunStatus, SimulationDetail } from "../types";

const runStatusLabels: Record<ApiRunStatus, string> = {
  READY: "Sẵn sàng (READY)",
  RUNNING: "Đang chạy (RUNNING)",
  PAUSED: "Tạm dừng (PAUSED)",
  STOPPED: "Đã dừng (STOPPED)",
};

const runStatusBadgeClass: Record<ApiRunStatus, string> = {
  READY: "ready",
  RUNNING: "running",
  PAUSED: "paused",
  STOPPED: "stopped",
};

const wsStatusLabels: Record<WsConnectionState, string> = {
  idle: "Chưa kết nối WS",
  connecting: "Đang kết nối WS...",
  connected: "Realtime WS · Đã kết nối",
  reconnecting: "Mất kết nối WS · Đang kết nối lại...",
  closed: "WS đã đóng",
};

function formatUtcDisplay(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("vi-VN", { hour12: false });
}

export interface SimulationLivePanelProps {
  simulationId: string | null;
  onSimulationSwitched?: (nextSimulation: SimulationDetail) => void;
}

export function SimulationLivePanel({
  simulationId,
  onSimulationSwitched,
}: SimulationLivePanelProps) {
  const {
    simulation,
    loading,
    actionBusy,
    error,
    retryableCommand,
    connectionState,
    wsError,
    refresh,
    start,
    pause,
    resume,
    stop,
    reset,
  } = useSimulation(simulationId, onSimulationSwitched);

  if (!simulationId) {
    return (
      <section className="panel">
        <div className="empty-state">
          <Icon name="sliders" size={28} />
          <h3>Chưa chọn phiên mô phỏng</h3>
          <p>
            Nhập <code>farm_id</code> để khởi tạo phiên mới hoặc nhập{" "}
            <code>simulation_id</code> hiện có để theo dõi trực tiếp qua
            WebSocket.
          </p>
        </div>
      </section>
    );
  }

  const hasPending = Boolean(simulation?.pending_command_id);
  const status = simulation?.status ?? null;
  const sensors = simulation?.latest_telemetry?.sensors ?? null;

  const canStart = status === "READY" && !hasPending && !actionBusy;
  const canPause = status === "RUNNING" && !hasPending && !actionBusy;
  const canResume = status === "PAUSED" && !hasPending && !actionBusy;
  const canStop =
    (status === "RUNNING" ||
      status === "PAUSED" ||
      (status === "READY" && hasPending)) &&
    !actionBusy;
  const canReset = status === "STOPPED" && !hasPending && !actionBusy;

  const sensorCards: {
    key: string;
    label: string;
    value: string;
    unit: string;
    icon: IconName;
  }[] = [
    {
      key: "soil_moisture_percent",
      label: "Độ ẩm đất",
      value: sensors ? sensors.soil_moisture_percent.toFixed(1) : "—",
      unit: "%",
      icon: "water",
    },
    {
      key: "temperature_c",
      label: "Nhiệt độ không khí",
      value: sensors ? sensors.temperature_c.toFixed(1) : "—",
      unit: "°C",
      icon: "temp",
    },
    {
      key: "air_humidity_percent",
      label: "Độ ẩm không khí",
      value: sensors ? sensors.air_humidity_percent.toFixed(1) : "—",
      unit: "%",
      icon: "cloud",
    },
    {
      key: "light_lux",
      label: "Cường độ ánh sáng",
      value: sensors ? Math.round(sensors.light_lux).toLocaleString("vi-VN") : "—",
      unit: "lux",
      icon: "sun",
    },
    {
      key: "rainfall_mm_h",
      label: "Lượng mưa",
      value: sensors ? sensors.rainfall_mm_h.toFixed(2) : "—",
      unit: "mm/h",
      icon: "water",
    },
    {
      key: "wind_speed_m_s",
      label: "Tốc độ gió",
      value: sensors ? sensors.wind_speed_m_s.toFixed(2) : "—",
      unit: "m/s",
      icon: "wind",
    },
    {
      key: "nitrogen_mg_kg",
      label: "Nitrogen (N)",
      value: sensors ? sensors.nitrogen_mg_kg.toFixed(1) : "—",
      unit: "mg/kg",
      icon: "leaf",
    },
    {
      key: "phosphorus_mg_kg",
      label: "Phosphorus (P)",
      value: sensors ? sensors.phosphorus_mg_kg.toFixed(1) : "—",
      unit: "mg/kg",
      icon: "leaf",
    },
    {
      key: "potassium_mg_kg",
      label: "Potassium (K)",
      value: sensors ? sensors.potassium_mg_kg.toFixed(1) : "—",
      unit: "mg/kg",
      icon: "leaf",
    },
  ];

  return (
    <div className="control-stack">
      {connectionState === "reconnecting" && (
        <div className="notice" role="status">
          <Icon name="info" size={18} />
          <span>
            {wsError ??
              "Đang tự động kết nối lại WebSocket; trạng thái mới nhất sẽ được đồng bộ lại qua REST API ngay khi kết nối thành công."}
          </span>
        </div>
      )}

      {error && (
        <div className="notice" role="alert">
          <Icon name="info" size={18} />
          <div className="flex flex-wrap items-center justify-between gap-3 full">
            <span>
              <strong>Lỗi:</strong> {error}
            </span>
            {retryableCommand && (
              <button
                type="button"
                className="button secondary small-button"
                disabled={actionBusy}
                onClick={() => {
                  const { action, commandId } = retryableCommand;
                  if (action === "start") void start(commandId);
                  else if (action === "pause") void pause(commandId);
                  else if (action === "resume") void resume(commandId);
                  else void stop(commandId);
                }}
              >
                <Icon name="reset" size={15} />
                Thử lại cùng command_id
              </button>
            )}
          </div>
        </div>
      )}

      <section className="panel">
        <div className="panel-heading flex-wrap gap-3">
          <div>
            <h2>
              Phiên mô phỏng{" "}
              <span className="mono">{simulationId.slice(0, 8)}…</span>
            </h2>
            <p className="muted mono text-xs break-all">
              simulation_id: {simulationId}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {status && (
              <span className={`badge ${runStatusBadgeClass[status]}`}>
                <i />
                {runStatusLabels[status]}
              </span>
            )}
            <span
              className={`badge ${
                connectionState === "connected"
                  ? "running"
                  : connectionState === "reconnecting"
                    ? "paused"
                    : "ready"
              }`}
            >
              <i />
              {wsStatusLabels[connectionState]}
            </span>
            <button
              type="button"
              className="button secondary small-button"
              onClick={() => void refresh()}
              disabled={loading}
            >
              <Icon name="clock" size={15} />
              {loading ? "Đang tải..." : "Làm mới REST"}
            </button>
          </div>
        </div>

        {loading && !simulation ? (
          <p className="muted mt-4">Đang tải dữ liệu phiên mô phỏng từ API...</p>
        ) : simulation ? (
          <div className="mt-4 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 text-sm">
              <div className="rounded-lg border border-[#e7ece8] bg-[#f6f8f7] p-3">
                <div className="muted text-xs">Nông trại (Snapshot)</div>
                <strong className="block mt-1">
                  {simulation.farm_config.name}
                </strong>
                <span className="muted text-xs mono break-all">
                  {simulation.farm_id}
                </span>
              </div>
              <div className="rounded-lg border border-[#e7ece8] bg-[#f6f8f7] p-3">
                <div className="muted text-xs">Worker phụ trách</div>
                <strong className="block mt-1 mono">
                  {simulation.worker_id ?? "Chưa gán (NULL)"}
                </strong>
                <span className="muted text-xs">
                  Tốc độ: {simulation.farm_config.simulation.speed_multiplier}× ·
                  Seed: {simulation.farm_config.simulation.random_seed}
                </span>
              </div>
              <div className="rounded-lg border border-[#e7ece8] bg-[#f6f8f7] p-3">
                <div className="muted text-xs">Lệnh đang chờ (Pending)</div>
                <strong className="block mt-1 mono text-xs break-all">
                  {simulation.pending_command_id ?? "Không có"}
                </strong>
                {simulation.stop_reason && (
                  <span className="muted text-xs">
                    Lý do dừng: <code>{simulation.stop_reason}</code>
                  </span>
                )}
              </div>
              <div className="rounded-lg border border-[#e7ece8] bg-[#f6f8f7] p-3">
                <div className="muted text-xs">Đồng hồ mô phỏng & Sequence</div>
                <strong className="block mt-1 text-xs">
                  {formatUtcDisplay(
                    simulation.latest_telemetry?.simulated_time ??
                      simulation.initial_simulated_time,
                  )}
                </strong>
                <span className="muted text-xs mono">
                  Seq telemetry:{" "}
                  {simulation.latest_telemetry?.sequence ?? "—"} · Seq lifecycle:{" "}
                  {simulation.last_lifecycle_sequence ?? "—"}
                </span>
              </div>
            </div>

            {hasPending && (
              <div className="notice" role="status">
                <Icon name="clock" size={18} />
                <span>
                  Đang chờ Worker <strong>{simulation.worker_id}</strong> xác
                  nhận lệnh{" "}
                  <code className="mono">{simulation.pending_command_id}</code>.
                  Các nút chuyển trạng thái đang tạm khóa để tránh xung đột.
                </span>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                className="button primary small-button"
                disabled={!canStart}
                onClick={() => void start()}
              >
                <Icon name="play" size={15} />
                Start
              </button>
              <button
                type="button"
                className="button secondary small-button"
                disabled={!canPause}
                onClick={() => void pause()}
              >
                <Icon name="pause" size={15} />
                Pause
              </button>
              <button
                type="button"
                className="button primary small-button"
                disabled={!canResume}
                onClick={() => void resume()}
              >
                <Icon name="play" size={15} />
                Resume
              </button>
              <button
                type="button"
                className="button secondary small-button"
                disabled={!canStop}
                onClick={() => void stop()}
              >
                <Icon name="stop" size={15} />
                Stop
              </button>
              <button
                type="button"
                className="button secondary small-button"
                disabled={!canReset}
                onClick={() => void reset()}
              >
                <Icon name="reset" size={15} />
                Reset (Tạo phiên READY mới)
              </button>
            </div>
          </div>
        ) : null}
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Thông số cảm biến Realtime (9 chỉ số)</h2>
            <p className="muted">
              Cập nhật tự động từ luồng Worker → RabbitMQ → Consumer →
              PostgreSQL → WebSocket
            </p>
          </div>
          {simulation?.latest_telemetry && (
            <span className="tag mono">
              seq #{simulation.latest_telemetry.sequence}
            </span>
          )}
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {sensorCards.map((item) => (
            <div
              key={item.key}
              className="flex items-center gap-3 rounded-xl border border-[#e7ece8] bg-white p-3.5"
            >
              <span className="sensor-icon green">
                <Icon name={item.icon} size={20} />
              </span>
              <div>
                <div className="muted text-xs">{item.label}</div>
                <div className="text-lg font-semibold">
                  {item.value}{" "}
                  <small className="text-xs font-normal text-[#728078]">
                    {item.unit}
                  </small>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>
      {simulation?.simulation_id === simulationId && (
        <ControlPanel
          key={simulationId}
          farm={{
            status: simulation.status.toLowerCase() as RunStatus,
            weather: simulation.farm_config.weather,
          }}
          simulationId={simulationId}
          disabled={hasPending || actionBusy}
        />
      )}
    </div>
  );
}
