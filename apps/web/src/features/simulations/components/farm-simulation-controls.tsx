"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/icon";
import type { Farm } from "@/lib/demo-data";
import { formatVietnamDateTime } from "@/lib/vietnam-time";
import {
  createFarmSimulation,
  listFarmSimulations,
  newCommandId,
  SimulationApiError,
} from "../api";
import type { FarmRunSummary } from "../types";
import { SimulationLivePanel } from "./simulation-live-panel";

export function FarmSimulationControls({
  farmId,
  farms,
  onFarmSelected,
  initialSimulationId,
}: {
  farmId: string;
  farms: Pick<Farm, "id" | "name">[];
  onFarmSelected: (farmId: string) => void;
  initialSimulationId?: string;
}) {
  const [runs, setRuns] = useState<FarmRunSummary[]>([]);
  const [simulationId, setSimulationId] = useState<string | null>(
    initialSimulationId ?? null,
  );
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [retryId, setRetryId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    void listFarmSimulations(farmId, { limit: 100, signal: controller.signal })
      .then(({ items }) => {
        if (controller.signal.aborted) return;
        setRuns(items);
        const preferred =
          items.find((run) => run.status !== "STOPPED") ?? items[0];
        setSimulationId(
          (current) => current ?? preferred?.simulation_id ?? null,
        );
        setError(null);
      })
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [farmId, loadAttempt]);

  async function create() {
    const commandId = retryId ?? newCommandId();
    setCreating(true);
    setError(null);
    try {
      const run = await createFarmSimulation(farmId, { commandId });
      setRetryId(null);
      setSimulationId(run.simulation_id);
      setLoadAttempt((attempt) => attempt + 1);
    } catch (err) {
      if (err instanceof SimulationApiError && err.code === "OPEN_RUN_EXISTS") {
        setRetryId(null);
        setSimulationId(null);
        setLoadAttempt((attempt) => attempt + 1);
      } else {
        setRetryId(
          err instanceof SimulationApiError && err.code !== "BROKER_UNAVAILABLE"
            ? null
            : commandId,
        );
        setError(
          err instanceof Error
            ? err.message
            : "Không thể khởi tạo phiên mô phỏng.",
        );
      }
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="simulation-stack">
      <section
        className="panel simulation-picker"
        aria-label="Chọn nông trại và phiên"
      >
        <div className="simulation-picker-row">
          <label>
            Chọn nông trại
            <select
              value={farmId}
              onChange={(event) => onFarmSelected(event.target.value)}
            >
              {farms.map((farm) => (
                <option key={farm.id} value={farm.id}>
                  {farm.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Phiên mô phỏng
            <select
              value={simulationId ?? ""}
              onChange={(event) => setSimulationId(event.target.value || null)}
              disabled={loading || creating || runs.length === 0}
            >
              {!simulationId && (
                <option value="">
                  {loading ? "Đang tải…" : "Chưa có phiên"}
                </option>
              )}
              {simulationId &&
                !runs.some((run) => run.simulation_id === simulationId) && (
                  <option value={simulationId}>
                    {simulationId.slice(0, 8)}
                  </option>
                )}
              {runs.map((run) => (
                <option key={run.simulation_id} value={run.simulation_id}>
                  {formatVietnamDateTime(run.created_at)} ·{" "}
                  {run.simulation_id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <div className="simulation-picker-actions">
            <button
              className="button primary"
              type="button"
              disabled={loading || creating}
              onClick={() => void create()}
            >
              <Icon name="plus" size={17} />
              {creating
                ? "Đang gửi…"
                : retryId
                  ? "Thử lại tạo phiên"
                  : "Tạo và bắt đầu phiên"}
            </button>
            <button
              className="button secondary simulation-icon-button"
              type="button"
              disabled={loading || creating}
              aria-label="Tải lại danh sách phiên"
              title="Tải lại danh sách phiên"
              onClick={() => setLoadAttempt((attempt) => attempt + 1)}
            >
              <Icon name="reset" size={18} />
            </button>
          </div>
        </div>
        {error && (
          <p className="notice warning" role="alert">
            {error}
          </p>
        )}
      </section>
      {simulationId && (
        <SimulationLivePanel
          simulationId={simulationId}
          onSimulationSwitched={(run) => {
            setSimulationId(run.simulation_id);
            setRuns((prev) => {
              const summary: FarmRunSummary = {
                simulation_id: run.simulation_id,
                status: run.status,
                created_at: run.created_at,
              };
              const updated = prev.map((item) =>
                item.simulation_id === run.simulation_id
                  ? summary
                  : item.status !== "STOPPED"
                    ? { ...item, status: "STOPPED" as const }
                    : item,
              );
              return updated.some((item) => item.simulation_id === run.simulation_id)
                ? updated
                : [summary, ...updated];
            });
          }}
        />
      )}
      {!simulationId && !loading && !error && (
        <section className="panel simulation-empty">
          <span className="sensor-icon green">
            <Icon name="sliders" size={23} />
          </span>
          <h2>Nông trại chưa có phiên mô phỏng</h2>
          <p>Tạo phiên đầu tiên để theo dõi số đo và điều khiển nông trại.</p>
        </section>
      )}
    </div>
  );
}
