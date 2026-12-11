"use client";

import { useState, type FormEvent } from "react";
import { Icon, type IconName } from "@/components/icon";
import { type Farm, type Weather, weatherLabels } from "@/lib/demo-data";
import type { ActionTransport } from "../api";
import { useSimulationActions } from "../hooks/use-simulation-actions";
import {
  COMMAND_STATUS_LABELS,
  NPK_RATIO_PRESETS,
  validateFertilizeInput,
  type ActionCommandRecord,
  type CreateActionRequest,
} from "../types";

const CUSTOM_RATIO = "custom";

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
  disabled = false,
  transport,
  pollIntervalMs,
  onCommandUpdated,
}: {
  farm: Pick<Farm, "status" | "weather">;
  onAction?: (
    title: string,
    detail: string,
    kind: "water" | "leaf" | "sun",
    weather?: Weather,
  ) => void;
  simulationId?: string;
  disabled?: boolean;
  transport?: ActionTransport;
  pollIntervalMs?: number;
  onCommandUpdated?: (command: ActionCommandRecord) => void;
}) {
  const [water, setWater] = useState("50");
  const [fertilizer, setFertilizer] = useState("5");
  const [ratio, setRatio] = useState("16–16–8");
  const [customN, setCustomN] = useState("16");
  const [customP, setCustomP] = useState("16");
  const [customK, setCustomK] = useState("8");
  const [validationError, setValidationError] = useState<string | null>(null);

  const isConnected = Boolean(simulationId);
  const {
    commands,
    submitting,
    errorMessage: apiError,
    dispatchCommand,
    retryCommand,
  } = useSimulationActions({
    simulationId,
    transport,
    pollIntervalMs,
    onCommandUpdated,
  });

  const enabled = farm.status === "running" && !disabled && !submitting;
  const appliedWeather = commands.find(
    (command) => command.type === "CHANGE_WEATHER" && command.status === "applied",
  )?.payload.weather;
  const weather = (appliedWeather as Weather | undefined) ?? farm.weather;

  async function submitBackendAction(
    request: CreateActionRequest,
    fallbackTitle: string,
    fallbackDetail: string,
    kind: "water" | "leaf" | "sun",
    weather?: Weather,
  ) {
    if (!isConnected) {
      onAction?.(fallbackTitle, fallbackDetail, kind, weather);
      return;
    }
    const result = await dispatchCommand(request);
    if (result && result.status === "applied") {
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
        command_id: crypto.randomUUID(),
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
        command_id: crypto.randomUUID(),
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
    void submitBackendAction(
      {
        command_id: crypto.randomUUID(),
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
      <div className="notice">
        <Icon name="info" size={18} />
        <span>
          {isConnected
            ? "Lệnh điều khiển được gửi qua API và chỉ xác nhận thành công sau khi Worker phản hồi."
            : "Thao tác demo được ghi vào nhật ký. Các giá trị cảm biến mẫu không thay đổi."}
        </span>
      </div>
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
      <div className="control-grid">
        <section className="panel control-card">
          <span className="sensor-icon blue">
            <Icon name="water" size={24} />
          </span>
          <h2>Tưới nước</h2>
          <p className="muted">Bổ sung nước cho lớp đất mô phỏng.</p>
          <form onSubmit={waterSubmit}>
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
          </form>
        </section>
        <section className="panel control-card">
          <span className="sensor-icon purple">
            <Icon name="leaf" size={24} />
          </span>
          <h2>Bón phân</h2>
          <p className="muted">Thiết lập lượng phân và thành phần NPK.</p>
          <form onSubmit={fertilizerSubmit}>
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
            <p className="form-note">
              Quy đổi dinh dưỡng (N–P₂O₅–K₂O) sẽ do mô hình đất xử lý. Tổng tỷ lệ ≤ 100%.
            </p>
            <button
              type="submit"
              className="button primary full"
              disabled={!enabled}
            >
              <Icon name="leaf" size={17} />
              Bón phân
            </button>
          </form>
        </section>
      </div>
      <section className="panel weather-panel">
        <div className="panel-heading">
          <div>
            <h2>Kịch bản thời tiết</h2>
            <p className="muted">
              Khám phá nông trại trong những điều kiện khác nhau.
            </p>
          </div>
          <span className="tag">{weatherLabels[weather]}</span>
        </div>
        <div className="weather-options">
          {(
            [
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
            ] as {
              key: Weather;
              icon: IconName;
              text: string;
              detail: string;
            }[]
          ).map((option) => (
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
              <span>{option.detail}</span>
              {weather === option.key && (
                <Icon name="check" size={16} className="weather-check" />
              )}
            </button>
          ))}
        </div>
      </section>
      {isConnected && (
        <section className="panel activity-panel" aria-label="Trạng thái lệnh điều khiển">
          <div className="panel-heading">
            <h2>Trạng thái lệnh điều khiển</h2>
            <span className="tag">{commands.length} lệnh</span>
          </div>
          {commands.length === 0 ? (
            <p className="muted">Chưa có lệnh điều khiển nào được gửi trong phiên này.</p>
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
                      {command.error_message ? ` · ${command.error_message}` : ""}
                    </p>
                  </div>
                  {command.status === "failed" && command.failure_source === "publish" && (
                    <button
                      type="button"
                      className="button secondary small-button"
                      disabled={!enabled}
                      onClick={() => void retryCommand(command)}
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
    </div>
  );
}
