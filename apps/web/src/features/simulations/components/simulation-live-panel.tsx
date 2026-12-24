"use client";

import { useEffect, useId, useRef, useState, type CSSProperties } from "react";
import { Icon, type IconName } from "@/components/icon";
import { ControlPanel } from "@/features/farm-control/components/control-panel";
import { statusLabels, type RunStatus } from "@/lib/demo-data";
import { formatVietnamDateTime, VIETNAM_TIME_LABEL } from "@/lib/vietnam-time";
import type { WsConnectionState } from "@/lib/websocket";
import { getSimulation, listFarmSimulations } from "../api";
import { useSimulation } from "../hooks/use-simulation";
import type { ReadingHighlights } from "../hooks/use-soil-reading-feedback";
import type { SensorValues, SimulationDetail } from "../types";
import { SimulationCharts } from "./simulation-charts";
import {
  getSensorMoodAttributes,
  SensorTileBackdrop,
} from "./simulation-readings-backdrop";
import readingStyles from "./simulation-readings.module.css";

const connectionLabels: Record<WsConnectionState, string> = {
  idle: "Chưa kết nối",
  connecting: "Đang kết nối",
  connected: "Trực tiếp",
  reconnecting: "Đang kết nối lại",
  closed: "Mất kết nối",
};

type SensorCard = {
  key: keyof SensorValues;
  label: string;
  unit: string;
  icon: IconName;
  color: "blue" | "orange" | "green" | "purple";
  decimals: number;
  max: number;
  element?: "N" | "P" | "K";
};

const environmentSensors: SensorCard[] = [
  {
    key: "soil_moisture_percent",
    label: "Độ ẩm đất",
    unit: "%",
    icon: "water",
    color: "blue",
    decimals: 1,
    max: 100,
  },
  {
    key: "temperature_c",
    label: "Nhiệt độ",
    unit: "°C",
    icon: "temp",
    color: "orange",
    decimals: 1,
    max: 45,
  },
  {
    key: "air_humidity_percent",
    label: "Độ ẩm không khí",
    unit: "%",
    icon: "cloud",
    color: "blue",
    decimals: 1,
    max: 100,
  },
  {
    key: "light_lux",
    label: "Ánh sáng",
    unit: "lux",
    icon: "sun",
    color: "orange",
    decimals: 0,
    max: 80000,
  },
  {
    key: "rainfall_mm_h",
    label: "Lượng mưa",
    unit: "mm/h",
    icon: "water",
    color: "blue",
    decimals: 2,
    max: 30,
  },
  {
    key: "wind_speed_m_s",
    label: "Tốc độ gió",
    unit: "m/s",
    icon: "wind",
    color: "green",
    decimals: 2,
    max: 15,
  },
];

const nutrientSensors: SensorCard[] = [
  {
    key: "nitrogen_mg_kg",
    label: "Nitơ (N)",
    unit: "mg/kg",
    icon: "leaf",
    color: "green",
    decimals: 1,
    max: 250,
    element: "N",
  },
  {
    key: "phosphorus_mg_kg",
    label: "Phốt pho (P)",
    unit: "mg/kg",
    icon: "leaf",
    color: "purple",
    decimals: 1,
    max: 120,
    element: "P",
  },
  {
    key: "potassium_mg_kg",
    label: "Kali (K)",
    unit: "mg/kg",
    icon: "leaf",
    color: "orange",
    decimals: 1,
    max: 300,
    element: "K",
  },
];

const actionReadings = [
  ...environmentSensors.filter(
    ({ key }) =>
      key === "soil_moisture_percent" ||
      key === "temperature_c" ||
      key === "rainfall_mm_h",
  ),
  ...nutrientSensors,
];

function formatReading(value: number | undefined, decimals: number) {
  return (
    value?.toLocaleString("vi-VN", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }) ?? "—"
  );
}

function ReadingHighlight({
  sensor,
  eventId,
}: {
  sensor: keyof SensorValues;
  eventId?: string;
}) {
  return eventId ? (
    <span
      key={eventId}
      className="simulation-reading-highlight"
      data-reading-highlight={sensor}
      aria-hidden="true"
    />
  ) : null;
}

function SensorGroup({
  title,
  cards,
  values,
  highlights,
  live = false,
  running = false,
}: {
  title: string;
  cards: SensorCard[];
  values: SensorValues | undefined;
  highlights: ReadingHighlights;
  live?: boolean;
  running?: boolean;
}) {
  return (
    <section className={`panel simulation-sensors ${readingStyles.group}`}>
      <div className={readingStyles.groupHead}>
        <h3>{title}</h3>
        {live && <span className={readingStyles.liveDot} aria-hidden="true" />}
      </div>
      <dl className="simulation-sensor-grid">
        {cards.map(({ key, label, unit, icon, color, decimals, max, element }) => {
          const value = values?.[key];
          const pct =
            value !== undefined && Number.isFinite(value)
              ? Math.max(0, Math.min(100, (value / max) * 100))
              : 0;
          const moodAttrs = getSensorMoodAttributes(key, value);
          return (
            <div
              key={key}
              className={`simulation-sensor-card ${readingStyles.card}`}
              data-sensor={key}
              data-tone={color}
              data-motion={running ? "running" : "paused"}
              data-thermal={moodAttrs["data-thermal"]}
              data-phase={moodAttrs["data-phase"]}
              data-rain={moodAttrs["data-rain"]}
              data-wind={moodAttrs["data-wind"]}
              style={{ "--level": `${pct.toFixed(1)}%` } as CSSProperties}
            >
              <SensorTileBackdrop sensor={key} value={value} percent={pct} />
              <ReadingHighlight sensor={key} eventId={highlights[key]} />
              <dt>
                {element ? (
                  <span
                    className={readingStyles.elementTile}
                    data-tone={color}
                    aria-hidden="true"
                  >
                    {element}
                  </span>
                ) : (
                  <span className={`sensor-icon ${color}`}>
                    <Icon name={icon} size={16} />
                  </span>
                )}
                {label}
              </dt>
              <dd>
                {formatReading(value, decimals)}
                <small>{unit}</small>
              </dd>
              <div className={readingStyles.bar} aria-hidden="true">
                <div
                  className={readingStyles.barFill}
                  style={{ width: `${pct.toFixed(1)}%` }}
                />
              </div>
            </div>
          );
        })}
      </dl>
    </section>
  );
}

export interface SimulationLivePanelProps {
  simulationId: string | null;
  onSimulationSwitched?: (nextSimulation: SimulationDetail) => void;
}

export function SimulationLivePanel({
  simulationId,
  onSimulationSwitched,
}: SimulationLivePanelProps) {
  const readingsId = useId();
  const [failoverSearching, setFailoverSearching] = useState(false);
  const [prefetchedSimulation, setPrefetchedSimulation] =
    useState<SimulationDetail | null>(null);
  const [failoverNotice, setFailoverNotice] = useState<{
    sourceSimId: string;
    targetSimId: string;
    text: string;
  } | null>(null);
  const onSwitchedRef = useRef(onSimulationSwitched);
  useEffect(() => {
    onSwitchedRef.current = onSimulationSwitched;
  });

  const {
    simulation,
    recentTelemetry,
    loading,
    actionBusy,
    actionEventId,
    trackSoilAction,
    cancelSoilAction,
    readingHighlights,
    error,
    retryableCommand,
    connectionState,
    refresh,
    start,
    pause,
    resume,
    stop,
    reset,
  } = useSimulation(simulationId, onSimulationSwitched, prefetchedSimulation);

  useEffect(() => {
    if (
      failoverNotice &&
      simulationId !== failoverNotice.targetSimId &&
      simulationId !== failoverNotice.sourceSimId
    ) {
      setFailoverNotice(null);
    }
  }, [simulationId, failoverNotice]);

  const lostFarmId =
    simulation?.status === "STOPPED" && simulation.stop_reason === "worker_lost"
      ? simulation.farm_id
      : null;
  const lostSimId = lostFarmId ? simulation?.simulation_id ?? null : null;
  const lostWorkerId = lostFarmId ? simulation?.worker_id ?? null : null;

  useEffect(() => {
    if (!lostFarmId || !lostSimId || !onSwitchedRef.current) {
      setFailoverSearching(false);
      return;
    }
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    const maxAttempts = 10;
    setFailoverSearching(true);

    async function findReplacement() {
      if (controller.signal.aborted) return;
      attempts += 1;
      try {
        const { items } = await listFarmSimulations(lostFarmId!, {
          limit: 10,
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        const replacement = items.find(
          (run) => run.status !== "STOPPED" && run.simulation_id !== lostSimId,
        );
        if (replacement) {
          const nextDetail = await getSimulation(
            replacement.simulation_id,
            controller.signal,
          );
          if (controller.signal.aborted) return;
          const oldLabel = lostWorkerId ?? "Worker cũ";
          const newLabel = nextDetail.worker_id ?? "Worker dự phòng";
          setFailoverSearching(false);
          setPrefetchedSimulation(nextDetail);
          setFailoverNotice({
            sourceSimId: lostSimId!,
            targetSimId: nextDetail.simulation_id,
            text: `Auto-Failover: ${oldLabel} mất kết nối — đã tự động chuyển sang phiên mới (${nextDetail.simulation_id.slice(0, 8)}…) trên ${newLabel}.`,
          });
          onSwitchedRef.current?.(nextDetail);
          return;
        }
      } catch {
        if (controller.signal.aborted) return;
      }
      if (attempts < maxAttempts && !controller.signal.aborted) {
        timer = setTimeout(() => void findReplacement(), 1500);
      } else if (!controller.signal.aborted) {
        setFailoverSearching(false);
      }
    }

    void findReplacement();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [lostFarmId, lostSimId, lostWorkerId]);

  if (!simulationId) {
    return (
      <section className="panel simulation-empty">
        <span className="sensor-icon green">
          <Icon name="sliders" size={23} />
        </span>
        <h2>Chưa chọn phiên mô phỏng</h2>
        <p>Tạo phiên cho một nông trại hoặc mở bằng mã phiên.</p>
      </section>
    );
  }

  const hasPending = Boolean(simulation?.pending_command_id);
  const status = simulation?.status;
  const uiStatus = status?.toLowerCase() as RunStatus | undefined;
  const telemetry = simulation?.latest_telemetry;
  const canControl = !hasPending && !actionBusy;
  const showStop =
    status === "RUNNING" ||
    status === "PAUSED" ||
    (status === "READY" && hasPending);
  const refreshButton = (
    <button
      type="button"
      className="button secondary small-button"
      onClick={() => void refresh()}
      disabled={loading}
    >
      <Icon name="reset" size={15} />
      {loading ? "Đang tải…" : "Làm mới số đo"}
    </button>
  );

  return (
    <div className="simulation-stack">
      {failoverNotice && (
        <div className="notice simulation-feedback" role="status">
          <Icon name="server" size={18} />
          <span>{failoverNotice.text}</span>
          <button
            type="button"
            className="button secondary small-button"
            onClick={() => setFailoverNotice(null)}
          >
            Đóng
          </button>
        </div>
      )}
      {error && (
        <div className="notice warning simulation-feedback" role="alert">
          <Icon name="info" size={18} />
          <span>{error}</span>
          {retryableCommand && (
            <button
              type="button"
              className="button secondary small-button"
              disabled={actionBusy}
              onClick={() => {
                const { action, commandId } = retryableCommand;
                const actions = { start, pause, resume, stop };
                void actions[action](commandId);
              }}
            >
              Thử lại lệnh
            </button>
          )}
        </div>
      )}

      {simulation ? (
        <>
          <section
            className="panel simulation-summary"
            aria-label="Phiên mô phỏng"
          >
            <div className="simulation-hero">
              <div className="simulation-hero-header">
                <div>
                  <div className="simulation-run-id">
                    <Icon name="leaf" size={16} /> Phiên{" "}
                    {simulationId.slice(0, 8)}
                  </div>
                  <h2>{simulation.farm_config.name}</h2>
                </div>
                <div className="simulation-statuses">
                  {uiStatus && (
                    <span className={`badge ${uiStatus}`} role="status">
                      <i /> {statusLabels[uiStatus]}
                    </span>
                  )}
                  <span className={`simulation-connection ${connectionState}`}>
                    <i /> {connectionLabels[connectionState]}
                  </span>
                </div>
              </div>

              <dl className="simulation-meta">
                <div>
                  <dt>
                    <Icon name="clock" size={15} /> Thời gian mô phỏng
                  </dt>
                  <dd>
                    {formatVietnamDateTime(
                      telemetry?.simulated_time ??
                        simulation.initial_simulated_time,
                    )}{" "}
                    <small>{VIETNAM_TIME_LABEL}</small>
                  </dd>
                </div>
                <div>
                  <dt>
                    <Icon name="server" size={15} /> Worker phụ trách
                  </dt>
                  <dd>{simulation.worker_id ?? "Chưa gán"}</dd>
                </div>
                <div>
                  <dt>
                    <Icon name="sliders" size={15} /> Tốc độ mô phỏng
                  </dt>
                  <dd>{simulation.farm_config.simulation.speed_multiplier}×</dd>
                </div>
              </dl>
            </div>

            <div className="simulation-toolbar">
              <div className="simulation-run-actions">
                {status === "READY" && (
                  <button
                    type="button"
                    className="button primary"
                    disabled={!canControl}
                    onClick={() => void start()}
                  >
                    <Icon name="play" size={17} /> Bắt đầu
                  </button>
                )}
                {status === "RUNNING" && (
                  <button
                    type="button"
                    className="button secondary"
                    disabled={!canControl}
                    onClick={() => void pause()}
                  >
                    <Icon name="pause" size={17} /> Tạm dừng
                  </button>
                )}
                {status === "PAUSED" && (
                  <button
                    type="button"
                    className="button primary"
                    disabled={!canControl}
                    onClick={() => void resume()}
                  >
                    <Icon name="play" size={17} /> Tiếp tục
                  </button>
                )}
                {showStop && (
                  <button
                    type="button"
                    className="button secondary simulation-stop"
                    disabled={actionBusy}
                    onClick={() => void stop()}
                  >
                    <Icon name="stop" size={17} /> Dừng phiên
                  </button>
                )}
                {status === "STOPPED" && (
                  <button
                    type="button"
                    className="button secondary"
                    disabled={!canControl}
                    onClick={() => void reset()}
                  >
                    <Icon name="reset" size={17} /> Đặt lại phiên
                  </button>
                )}
              </div>
              {refreshButton}
            </div>

            {hasPending && (
              <p className="simulation-pending" role="status">
                <Icon name="clock" size={17} /> Đang chờ Worker xác nhận lệnh.
              </p>
            )}
            {simulation.stop_reason && (
              <p className="simulation-pending">
                <Icon name="info" size={17} />
                {simulation.stop_reason === "worker_lost"
                  ? failoverSearching
                    ? "Worker cũ mất kết nối — đang tự động chuyển sang phiên dự phòng…"
                    : "Phiên đã dừng do mất kết nối Worker."
                  : "Phiên đã dừng theo yêu cầu."}
              </p>
            )}
            <details className="simulation-details" key={simulation.farm_id}>
              <summary>Chi tiết kỹ thuật</summary>
              <dl>
                <div>
                  <dt>Mã phiên</dt>
                  <dd>{simulationId}</dd>
                </div>
                <div>
                  <dt>Mã nông trại</dt>
                  <dd>{simulation.farm_id}</dd>
                </div>
                <div>
                  <dt>Seed</dt>
                  <dd>{simulation.farm_config.simulation.random_seed}</dd>
                </div>
                <div>
                  <dt>Thứ tự số đo</dt>
                  <dd>{telemetry?.sequence ?? "—"}</dd>
                </div>
                <div>
                  <dt>Thứ tự vòng đời</dt>
                  <dd>{simulation.last_lifecycle_sequence ?? "—"}</dd>
                </div>
                {simulation.pending_command_id && (
                  <div>
                    <dt>Mã lệnh đang chờ</dt>
                    <dd>{simulation.pending_command_id}</dd>
                  </div>
                )}
              </dl>
            </details>
          </section>

          <div className="simulation-workbench-container">
            <div className="simulation-workbench">
              <section
                className="simulation-stack simulation-zone simulation-actions"
                aria-labelledby={`${readingsId}-actions`}
              >
                <header className="simulation-zone-heading">
                  <Icon name="sliders" size={19} />
                  <h2 id={`${readingsId}-actions`}>Điều khiển nông trại</h2>
                </header>
                <div className="panel simulation-reading-strip">
                  <div className="simulation-strip-heading">
                    <strong>
                      <Icon name="chart" size={15} /> Số đo mới nhất
                    </strong>
                    <a href={`#${readingsId}`}>Xem tất cả</a>
                  </div>
                  {telemetry ? (
                    <dl>
                      {actionReadings.map(({ key, label, unit, decimals }) => (
                        <div key={key}>
                          <dt>
                            {label}
                            <ReadingHighlight
                              sensor={key}
                              eventId={readingHighlights[key]}
                            />
                          </dt>
                          <dd>
                            {formatReading(telemetry.sensors[key], decimals)}{" "}
                            <small>{unit}</small>
                          </dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    <p className="simulation-strip-empty">
                      Chưa nhận được số đo
                    </p>
                  )}
                </div>
                <ControlPanel
                  key={simulation.farm_id}
                  farm={{
                    status: uiStatus ?? "ready",
                    weather: simulation.farm_config.weather,
                  }}
                  simulationId={simulationId}
                  actionEventId={actionEventId}
                  onSoilActionSubmitted={trackSoilAction}
                  onSoilActionFailed={cancelSoilAction}
                  disabled={!canControl}
                />
              </section>
              <section
                className="simulation-stack simulation-zone simulation-readings"
                id={readingsId}
                aria-labelledby={`${readingsId}-heading`}
              >
                <header className="simulation-zone-heading">
                  <Icon name="chart" size={19} />
                  <h2 id={`${readingsId}-heading`}>Thông số mô phỏng</h2>
                  {!telemetry && <span>Chưa nhận được số đo</span>}
                </header>
                <SimulationCharts
                  key={simulation.farm_id}
                  simulationId={simulationId}
                  latest={telemetry}
                  recent={recentTelemetry}
                  connected={connectionState === "connected"}
                />
                <div className="simulation-sensor-groups">
                  <SensorGroup
                    title="Môi trường"
                    cards={environmentSensors}
                    values={telemetry?.sensors}
                    highlights={readingHighlights}
                    live={status === "RUNNING" && connectionState === "connected"}
                    running={status === "RUNNING"}
                  />
                  <SensorGroup
                    title="Dinh dưỡng đất"
                    cards={nutrientSensors}
                    values={telemetry?.sensors}
                    highlights={readingHighlights}
                    running={status === "RUNNING"}
                  />
                </div>
              </section>
            </div>
          </div>
        </>
      ) : (
        <section className="panel simulation-empty" aria-busy={loading}>
          <span className="sensor-icon green">
            <Icon name="sliders" size={23} />
          </span>
          <h2>{error ? "Không tải được phiên" : "Đang tải phiên mô phỏng…"}</h2>
          {error && refreshButton}
        </section>
      )}
    </div>
  );
}
