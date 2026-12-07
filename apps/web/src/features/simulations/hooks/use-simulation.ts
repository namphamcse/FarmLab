"use client";

import { useCallback, useEffect, useState } from "react";
import type { WsConnectionState } from "@/lib/websocket";
import {
  SimulationApiError,
  getSimulation,
  newCommandId,
  pauseSimulation,
  resetSimulation,
  resumeSimulation,
  startSimulation,
  stopSimulation,
} from "../api";
import type {
  ApiRunStatus,
  RealtimeEnvelope,
  SensorValues,
  SimulationDetail,
  StopReason,
} from "../types";
import { useSimulationStream } from "./use-simulation-stream";

export type LifecycleActionKind = "start" | "pause" | "resume" | "stop";

export interface RetryableCommandState {
  action: LifecycleActionKind;
  commandId: string;
  message: string;
}

export interface UseSimulationResult {
  simulation: SimulationDetail | null;
  loading: boolean;
  actionBusy: boolean;
  error: string | null;
  retryableCommand: RetryableCommandState | null;
  connectionState: WsConnectionState;
  wsError: string | null;
  refresh: () => Promise<void>;
  start: (commandId?: string) => Promise<void>;
  pause: (commandId?: string) => Promise<void>;
  resume: (commandId?: string) => Promise<void>;
  stop: (commandId?: string) => Promise<void>;
  reset: () => Promise<SimulationDetail | null>;
}

export function useSimulation(
  simulationId: string | null,
  onResetCreated?: (newSimulation: SimulationDetail) => void,
): UseSimulationResult {
  const [simulation, setSimulation] = useState<SimulationDetail | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [actionBusy, setActionBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [retryableCommand, setRetryableCommand] =
    useState<RetryableCommandState | null>(null);

  const fetchSnapshot = useCallback(
    async (signal?: AbortSignal) => {
      if (!simulationId) {
        setSimulation(null);
        setError(null);
        return;
      }
      setLoading(true);
      try {
        const detail = await getSimulation(simulationId, signal);
        setSimulation(detail);
        setError(null);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setError(
          err instanceof Error
            ? err.message
            : "Không thể tải thông tin phiên mô phỏng.",
        );
      } finally {
        setLoading(false);
      }
    },
    [simulationId],
  );

  useEffect(() => {
    setRetryableCommand(null);
    if (!simulationId) {
      setSimulation(null);
      setError(null);
      return;
    }
    const controller = new AbortController();
    void fetchSnapshot(controller.signal);
    return () => controller.abort();
  }, [simulationId, fetchSnapshot]);

  const handleRealtimeEnvelope = useCallback((envelope: RealtimeEnvelope) => {
    setSimulation((prev) => {
      if (!prev || envelope.simulation_id !== prev.simulation_id) {
        return prev;
      }

      if (envelope.kind === "telemetry") {
        const data = envelope.data;
        const seq =
          typeof data.sequence === "number" ? data.sequence : Number.NaN;
        if (
          Number.isFinite(seq) &&
          prev.latest_telemetry &&
          seq <= prev.latest_telemetry.sequence
        ) {
          return prev;
        }
        const sensors = data.sensors as SensorValues | undefined;
        if (!sensors || typeof data.simulated_time !== "string") {
          return prev;
        }
        return {
          ...prev,
          latest_telemetry: {
            event_id: envelope.event_id,
            sequence: Number.isFinite(seq) ? seq : 1,
            simulated_time: data.simulated_time,
            sensors,
          },
        };
      }

      if (envelope.kind === "run_update") {
        const data = envelope.data;
        const nextStatus = (data.status as ApiRunStatus | undefined) ?? prev.status;
        const nextReason =
          (data.stop_reason as StopReason | null | undefined) ?? prev.stop_reason;
        return {
          ...prev,
          status: nextStatus,
          stop_reason: nextReason,
          pending_command_id: null,
          stopped_at:
            typeof data.stopped_at === "string" ? data.stopped_at : prev.stopped_at,
        };
      }

      if (envelope.kind === "event") {
        const data = envelope.data;
        const eventType = data.type;
        const seq =
          typeof data.sequence === "number" ? data.sequence : null;
        const payload = (data.payload as Record<string, unknown> | undefined) ?? {};
        const cmdId =
          typeof payload.command_id === "string" ? payload.command_id : null;

        if (eventType === "SIMULATION_STATUS_CHANGED") {
          if (prev.status === "STOPPED") {
            return prev;
          }
          if (
            seq !== null &&
            prev.last_lifecycle_sequence !== null &&
            seq <= prev.last_lifecycle_sequence
          ) {
            return prev;
          }
          const nextStatus =
            (payload.status as ApiRunStatus | undefined) ?? prev.status;
          const nextPending =
            cmdId && prev.pending_command_id === cmdId
              ? null
              : nextStatus === "STOPPED"
                ? null
                : prev.pending_command_id;

          return {
            ...prev,
            status: nextStatus,
            last_lifecycle_sequence: seq ?? prev.last_lifecycle_sequence,
            pending_command_id: nextPending,
            started_at:
              nextStatus === "RUNNING" && !prev.started_at
                ? typeof data.occurred_at === "string"
                  ? data.occurred_at
                  : prev.started_at
                : prev.started_at,
            stopped_at:
              nextStatus === "STOPPED"
                ? typeof data.occurred_at === "string"
                  ? data.occurred_at
                  : prev.stopped_at
                : prev.stopped_at,
            stop_reason:
              nextStatus === "STOPPED" ? "user_stop" : prev.stop_reason,
          };
        }

        if (eventType === "COMMAND_FAILED") {
          const code = typeof payload.code === "string" ? payload.code : "ERROR";
          const msg =
            typeof payload.message === "string"
              ? payload.message
              : "Worker từ chối lệnh lifecycle.";
          setError(`${code}: ${msg}`);
          return {
            ...prev,
            pending_command_id:
              cmdId && prev.pending_command_id === cmdId
                ? null
                : prev.pending_command_id,
          };
        }
      }

      return prev;
    });
  }, []);

  const handleReconnected = useCallback(() => {
    void fetchSnapshot();
  }, [fetchSnapshot]);

  const { connectionState, wsError } = useSimulationStream({
    simulationId,
    onEvent: handleRealtimeEnvelope,
    onReconnected: handleReconnected,
  });

  const dispatchLifecycle = useCallback(
    async (action: LifecycleActionKind, explicitCommandId?: string) => {
      if (!simulationId) return;
      const commandId = explicitCommandId ?? newCommandId();
      setActionBusy(true);
      setError(null);
      try {
        const res =
          action === "start"
            ? await startSimulation(simulationId, { commandId })
            : action === "pause"
              ? await pauseSimulation(simulationId, commandId)
              : action === "resume"
                ? await resumeSimulation(simulationId, commandId)
                : await stopSimulation(simulationId, commandId);

        setRetryableCommand(null);
        setSimulation((prev) =>
          prev
            ? {
                ...prev,
                status: res.status,
                worker_id: res.worker_id,
                pending_command_id: res.pending_command_id,
                stop_reason: res.stop_reason ?? prev.stop_reason,
              }
            : prev,
        );
      } catch (err) {
        const message =
          err instanceof Error ? err.message : "Gửi lệnh điều khiển thất bại.";
        setError(message);
        if (
          err instanceof SimulationApiError &&
          err.status === 503 &&
          err.code === "BROKER_UNAVAILABLE"
        ) {
          setRetryableCommand({ action, commandId, message });
          void fetchSnapshot();
        }
      } finally {
        setActionBusy(false);
      }
    },
    [simulationId, fetchSnapshot],
  );

  const reset = useCallback(async (): Promise<SimulationDetail | null> => {
    if (!simulationId) return null;
    setActionBusy(true);
    setError(null);
    try {
      const created = await resetSimulation(simulationId);
      setRetryableCommand(null);
      setSimulation(created);
      onResetCreated?.(created);
      return created;
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể đặt lại phiên mô phỏng.",
      );
      return null;
    } finally {
      setActionBusy(false);
    }
  }, [simulationId, onResetCreated]);

  return {
    simulation,
    loading,
    actionBusy,
    error,
    retryableCommand,
    connectionState,
    wsError,
    refresh: () => fetchSnapshot(),
    start: (cmdId) => dispatchLifecycle("start", cmdId),
    pause: (cmdId) => dispatchLifecycle("pause", cmdId),
    resume: (cmdId) => dispatchLifecycle("resume", cmdId),
    stop: (cmdId) => dispatchLifecycle("stop", cmdId),
    reset,
  };
}
