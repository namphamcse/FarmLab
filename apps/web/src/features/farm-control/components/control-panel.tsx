"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { Icon, type IconName } from "@/components/icon";
import { Toast, type ToastNotice } from "@/components/toast";
import { type Farm, type Weather, weatherLabels } from "@/lib/demo-data";
import type { ActionTransport } from "../api";
import { newCommandId } from "@/features/simulations/api";
import { useSimulationActions } from "../hooks/use-simulation-actions";
import {
  COMMAND_STATUS_LABELS,
  NPK_RATIO_PRESETS,
  validateFertilizeInput,
  type ActionCommandRecord,
  type CreateActionRequest,
  type SoilActionType,
} from "../types";
import { SoilActionEffect } from "./soil-action-effect";
import weatherStyles from "./weather-scene.module.css";

const CUSTOM_RATIO = "custom";
const weatherOptions = [
  {
    key: "sunny",
    icon: "sun",
    text: "Ngày nắng",
    detail: "Ánh sáng mạnh, ít mưa",
  },
  {
    key: "cloudy",
    icon: "cloud",
    text: "Nhiều mây",
    detail: "Mát mẻ, ánh sáng dịu",
  },
  {
    key: "rainy",
    icon: "water",
    text: "Mưa lớn",
    detail: "Tăng lượng nước trong đất",
  },
  {
    key: "storm",
    icon: "wind",
    text: "Giông bão",
    detail: "Mưa lớn và gió mạnh",
  },
] satisfies { key: Weather; icon: IconName; text: string; detail: string }[];

const rainDrops = Array.from({ length: 22 }, (_, index) => ({
  left: `${24 + index * 3.8}%`,
  top: `${(index * 23) % 83}%`,
  animationDelay: `-${(index * 97) % 690}ms`,
}));

function formatCommandSummary(command: ActionCommandRecord): string {
  const payload = command.payload;
  if (command.type === "IRRIGATE") {
    return `Tưới ${String(payload.water_liters ?? "")} L`;
  }
  if (command.type === "FERTILIZE") {
    return `Bón ${String(payload.fertilizer_kg ?? "")} kg (${String(payload.n_percent ?? 0)}-${String(payload.p2o5_percent ?? 0)}-${String(payload.k2o_percent ?? 0)})`;
  }
  const weather = String(payload.weather ?? "") as Weather;
  return `Thời tiết: ${weatherLabels[weather] ?? weather}`;
}

export function ControlPanel({
  farm,
  onAction,
  simulationId,
  actionEventId,
  disabled = false,
  transport,
  pollIntervalMs,
  onCommandUpdated,
  onSoilActionSubmitted,
  onSoilActionFailed,
}: {
  farm: Pick<Farm, "status" | "weather">;
  onAction?: (
    title: string,
    detail: string,
    kind: "water" | "leaf" | "sun",
    weather?: Weather,
  ) => void;
  simulationId?: string;
  actionEventId?: string | null;
  disabled?: boolean;
  transport?: ActionTransport;
  pollIntervalMs?: number;
  onCommandUpdated?: (command: ActionCommandRecord) => void;
  onSoilActionSubmitted?: (commandId: string, type: SoilActionType) => void;
  onSoilActionFailed?: (commandId: string) => void;
}) {
  const [water, setWater] = useState("50");
  const [fertilizer, setFertilizer] = useState("5");
  const [ratio, setRatio] = useState("16–16–8");
  const [customN, setCustomN] = useState("16");
  const [customP, setCustomP] = useState("16");
  const [customK, setCustomK] = useState("8");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastNotice | null>(null);
  const [irrigationBursts, setIrrigationBursts] = useState(0);
  const [fertilizerBursts, setFertilizerBursts] = useState(0);
  const toastCommandId = useRef<string | null>(null);
  const dismissToast = useCallback(() => setToast(null), []);
  const handleCommandUpdated = useCallback(
    (command: ActionCommandRecord) => {
      onCommandUpdated?.(command);
      if (toastCommandId.current !== command.command_id) return;
      const outcome =
        command.status === "applied"
          ? "success"
          : command.status === "failed"
            ? "error"
            : "pending";
      setToast({
        tone: outcome,
        message: formatCommandSummary(command),
        detail: COMMAND_STATUS_LABELS[command.status],
      });
    },
    [onCommandUpdated],
  );

  const isConnected = Boolean(simulationId);
  const {
    commands,
    submitting,
    errorMessage: apiError,
    dispatchCommand,
    retryCommand,
    refresh,
  } = useSimulationActions({
    simulationId,
    transport,
    pollIntervalMs,
    onCommandUpdated: handleCommandUpdated,
  });

  useEffect(() => {
    if (actionEventId) void refresh();
  }, [actionEventId, refresh]);

  const enabled = farm.status === "running" && !disabled && !submitting;
  const weatherCommands = commands.filter(
    (command) => command.type === "CHANGE_WEATHER",
  );
  const pendingWeather = weatherCommands.find(
    ({ status }) => status === "pending_publish" || status === "queued",
  );
  const appliedWeather = weatherCommands
    .filter(({ status }) => status === "applied")
    .sort(
      (first, second) =>
        Date.parse(second.finished_at ?? second.created_at) -
        Date.parse(first.finished_at ?? first.created_at),
    )[0];
  const weather =
    ((pendingWeather ?? appliedWeather)?.payload.weather as
      Weather | undefined) ?? farm.weather;

  function showSoilAction(
    command: Pick<ActionCommandRecord, "command_id" | "type">,
  ) {
    if (command.type === "CHANGE_WEATHER") return;
    if (command.type === "IRRIGATE") {
      setIrrigationBursts((count) => count + 1);
    } else {
      setFertilizerBursts((count) => count + 1);
    }
    if (isConnected) onSoilActionSubmitted?.(command.command_id, command.type);
  }

  async function submitBackendAction(
    request: CreateActionRequest,
    fallbackTitle: string,
    fallbackDetail: string,
    kind: "water" | "leaf" | "sun",
    weather?: Weather,
  ) {
    showSoilAction(request);
    if (!isConnected) {
      onAction?.(fallbackTitle, fallbackDetail, kind, weather);
      return;
    }
    toastCommandId.current = request.command_id;
    const result = await dispatchCommand(request);
    if (!result) {
      if (request.type !== "CHANGE_WEATHER") {
        onSoilActionFailed?.(request.command_id);
      }
      return;
    }
    if (result.status === "applied") {
      onAction?.(fallbackTitle, fallbackDetail, kind, weather);
    }
  }

  function waterSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setValidationError(null);
    if (!enabled || !event.currentTarget.reportValidity()) return;
    const liters = Number(water);
    if (!Number.isFinite(liters) || liters <= 0) {
      setValidationError("Lượng nước tưới phải lớn hơn 0 lít.");
      return;
    }
    void submitBackendAction(
      {
        command_id: newCommandId(),
        type: "IRRIGATE",
        payload: { water_liters: liters },
      },
      "Tưới nước",
      `${water} lít`,
      "water",
    );
  }

  function fertilizerSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setValidationError(null);
    if (!enabled || !event.currentTarget.reportValidity()) return;
    const kg = Number(fertilizer);
    const ratios =
      ratio === CUSTOM_RATIO
        ? {
            n_percent: Number(customN),
            p2o5_percent: Number(customP),
            k2o_percent: Number(customK),
          }
        : NPK_RATIO_PRESETS[ratio];

    const payload = {
      fertilizer_kg: kg,
      ...ratios,
    };
    const error = validateFertilizeInput(payload);
    if (error) {
      setValidationError(error);
      return;
    }

    const ratioLabel =
      ratio === CUSTOM_RATIO
        ? `${ratios.n_percent}–${ratios.p2o5_percent}–${ratios.k2o_percent}`
        : ratio;
    void submitBackendAction(
      {
        command_id: newCommandId(),
        type: "FERTILIZE",
        payload,
      },
      "Bón phân NPK",
      `${fertilizer} kg · Tỷ lệ ${ratioLabel}`,
      "leaf",
    );
  }

  function weatherSelect(option: { key: Weather; text: string }) {
    setValidationError(null);
    if (!enabled) return;
    if (option.key === weather && !pendingWeather) return;
    void submitBackendAction(
      {
        command_id: newCommandId(),
        type: "CHANGE_WEATHER",
        payload: { weather: option.key },
      },
      "Đổi thời tiết",
      option.text,
      "sun",
      option.key,
    );
  }

  return (
    <div className="control-stack">
      {farm.status !== "running" && (
        <div className="notice warning">
          <Icon name="pause" size={18} />
          <span>Bắt đầu hoặc tiếp tục phiên để sử dụng các điều khiển.</span>
        </div>
      )}
      {(validationError || apiError) && (
        <div className="notice warning" role="alert">
          <Icon name="info" size={18} />
          <span>{validationError ?? apiError}</span>
        </div>
      )}
      <section
        className={`panel weather-panel ${weatherStyles.panel}`}
        data-weather={weather}
      >
        <header className={weatherStyles.banner}>
          <div className={weatherStyles.scene} aria-hidden="true">
            <div className={weatherStyles.landscape} />
            <div className={weatherStyles.tint} />
            <div className={weatherStyles.sun} />
            <div className={weatherStyles.clouds} />
            <div className={weatherStyles.rain}>
              {rainDrops.map((drop) => (
                <span style={drop} key={drop.left} />
              ))}
            </div>
            <div className={weatherStyles.wind} />
          </div>
          <h2>Kịch bản thời tiết</h2>
          <span className={weatherStyles.badge}>
            <Icon
              name={
                weatherOptions.find(({ key }) => key === weather)?.icon ?? "sun"
              }
              size={15}
            />
            {weatherLabels[weather]}
            {pendingWeather &&
              ` · ${COMMAND_STATUS_LABELS[pendingWeather.status]}`}
          </span>
        </header>
        <div className="weather-options">
          {weatherOptions.map((option) => (
            <button
              type="button"
              key={option.key}
              disabled={!enabled}
              aria-label={option.text}
              aria-pressed={weather === option.key}
              className={`weather-option ${weather === option.key ? "selected" : ""}`}
              onClick={() => weatherSelect(option)}
            >
              <Icon name={option.icon} size={28} />
              <strong>{option.text}</strong>
              {weather === option.key && (
                <Icon
                  name={pendingWeather ? "clock" : "check"}
                  size={16}
                  className="weather-check"
                />
              )}
            </button>
          ))}
        </div>
      </section>
      <div className="control-grid">
        <form
          className="panel control-card"
          aria-label="Tưới nước"
          onSubmit={waterSubmit}
        >
          <label>
            Lượng nước (lít)
            <div className="unit-input">
              <input
                type="number"
                min="0.1"
                max="100000"
                step="0.1"
                required
                value={water}
                onChange={(e) => setWater(e.target.value)}
                disabled={!enabled}
              />
              <span>L</span>
            </div>
          </label>
          <div className="amount-presets">
            {[25, 50, 100].map((amount) => (
              <button
                type="button"
                key={amount}
                className={Number(water) === amount ? "selected" : ""}
                onClick={() => setWater(String(amount))}
                disabled={!enabled}
              >
                {amount} L
              </button>
            ))}
          </div>
          <button
            type="submit"
            className="button primary full"
            disabled={!enabled}
          >
            <Icon name="water" size={17} />
            Tưới nước
          </button>
          {irrigationBursts > 0 && (
            <SoilActionEffect key={irrigationBursts} kind="water" />
          )}
        </form>
        <form
          className="panel control-card"
          aria-label="Bón phân"
          onSubmit={fertilizerSubmit}
        >
          <div className="form-grid">
            <label>
              Khối lượng (kg)
              <input
                type="number"
                min="0.1"
                max="10000"
                step="0.1"
                required
                value={fertilizer}
                onChange={(e) => setFertilizer(e.target.value)}
                disabled={!enabled}
              />
            </label>
            <label>
              Tỷ lệ N–P–K
              <select
                value={ratio}
                onChange={(e) => setRatio(e.target.value)}
                disabled={!enabled}
              >
                <option>16–16–8</option>
                <option>20–20–15</option>
                <option>15–15–15</option>
                <option value={CUSTOM_RATIO}>Tùy chỉnh (%)</option>
              </select>
            </label>
          </div>
          {ratio === CUSTOM_RATIO && (
            <div className="form-grid">
              <label>
                N (%)
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="0.1"
                  required
                  value={customN}
                  onChange={(e) => setCustomN(e.target.value)}
                  disabled={!enabled}
                />
              </label>
              <label>
                P₂O₅ (%)
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="0.1"
                  required
                  value={customP}
                  onChange={(e) => setCustomP(e.target.value)}
                  disabled={!enabled}
                />
              </label>
              <label>
                K₂O (%)
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="0.1"
                  required
                  value={customK}
                  onChange={(e) => setCustomK(e.target.value)}
                  disabled={!enabled}
                />
              </label>
            </div>
          )}
          <button
            type="submit"
            className="button primary full"
            disabled={!enabled}
          >
            <Icon name="leaf" size={17} />
            Bón phân
          </button>
          {fertilizerBursts > 0 && (
            <SoilActionEffect key={fertilizerBursts} kind="fertilizer" />
          )}
        </form>
      </div>
      <details className="panel control-help">
        <summary>Hướng dẫn thao tác</summary>
        <div className="control-help-content">
          <p>
            <strong>Tưới nước.</strong> Lượng nước nhập được bổ sung vào lớp đất
            mô phỏng.
          </p>
          <p>
            <strong>Bón phân.</strong> Nhập khối lượng và tỷ lệ N–P₂O₅–K₂O trên
            nhãn phân. Tổng ba tỷ lệ tối đa là 100%. Mô hình đất tự quy đổi sang
            lượng N, P và K.
          </p>
          <p>
            <strong>Đổi thời tiết.</strong> Chọn một kịch bản cho các bước mô
            phỏng tiếp theo.
          </p>
          <ul>
            {weatherOptions.map(({ key, text, detail }) => (
              <li key={key}>
                {text} · {detail}
              </li>
            ))}
          </ul>
          <p>
            {isConnected
              ? "Xem kết quả Worker trả về trong mục Trạng thái lệnh điều khiển."
              : "Trong chế độ demo, thao tác chỉ được ghi vào nhật ký."}
          </p>
        </div>
      </details>
      {isConnected && (
        <section
          className="panel activity-panel"
          aria-label="Trạng thái lệnh điều khiển"
        >
          <div className="panel-heading">
            <h2>Trạng thái lệnh điều khiển</h2>
            <span className="tag">{commands.length} lệnh</span>
          </div>
          {commands.length === 0 ? (
            <p className="muted">
              Chưa có lệnh điều khiển nào được gửi trong phiên này.
            </p>
          ) : (
            <div>
              {commands.map((command) => (
                <div className="activity-row" key={command.command_id}>
                  <span
                    className={`activity-icon ${
                      command.type === "IRRIGATE"
                        ? "blue"
                        : command.type === "CHANGE_WEATHER"
                          ? "orange"
                          : "green"
                    }`}
                  >
                    <Icon
                      name={
                        command.type === "IRRIGATE"
                          ? "water"
                          : command.type === "CHANGE_WEATHER"
                            ? "sun"
                            : "leaf"
                      }
                      size={17}
                    />
                  </span>
                  <div>
                    <strong>{formatCommandSummary(command)}</strong>
                    <p>
                      {COMMAND_STATUS_LABELS[command.status]}
                      {command.error_message
                        ? ` · ${command.error_message}`
                        : ""}
                    </p>
                  </div>
                  {command.status === "failed" &&
                    command.failure_source === "publish" && (
                      <button
                        type="button"
                        className="button secondary small-button"
                        disabled={!enabled}
                        onClick={() => {
                          showSoilAction(command);
                          toastCommandId.current = command.command_id;
                          void retryCommand(command).then((result) => {
                            if (!result && command.type !== "CHANGE_WEATHER") {
                              onSoilActionFailed?.(command.command_id);
                            }
                          });
                        }}
                      >
                        Thử lại
                      </button>
                    )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}
      {toast && <Toast notice={toast} onDismiss={dismissToast} corner />}
    </div>
  );
}
