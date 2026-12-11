"use client";

import { useEffect, useState } from "react";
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
  initialSimulationId,
}: {
  farmId: string;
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
    <div className="control-stack">
      <section className="panel control-card">
        <div className="table-toolbar">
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
                  {new Date(run.created_at).toLocaleString("vi-VN")} ·{" "}
                  {run.simulation_id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <button
            className="button primary"
            type="button"
            disabled={loading || creating}
            onClick={() => void create()}
          >
            {creating
              ? "Đang gửi…"
              : retryId
                ? "Thử lại tạo phiên"
                : "Tạo và bắt đầu phiên"}
          </button>
          <button
            className="button secondary"
            type="button"
            disabled={loading || creating}
            onClick={() => setLoadAttempt((attempt) => attempt + 1)}
          >
            Tải lại danh sách phiên
          </button>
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
            setLoadAttempt((attempt) => attempt + 1);
          }}
        />
      )}
    </div>
  );
}
