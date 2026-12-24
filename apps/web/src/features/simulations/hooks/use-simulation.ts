"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { SoilActionType } from "@/features/farm-control/types";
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
  LatestTelemetry,
  RealtimeEnvelope,
  SensorValues,
  SimulationDetail,
  StopReason,
} from "../types";
import { useSimulationStream } from "./use-simulation-stream";
import {
  useSoilReadingFeedback,
  type ReadingHighlights,
} from "./use-soil-reading-feedback";

export type LifecycleActionKind = "start" | "pause" | "resume" | "stop";

export interface RetryableCommandState {
  action: LifecycleActionKind;
  commandId: string;
  message: string;
}

const TELEMETRY_BUFFER_LIMIT = 60;
const EMPTY_TELEMETRY: LatestTelemetry[] = [];

function appendTelemetrySample(
  prev: LatestTelemetry[],
  incoming: LatestTelemetry,
): LatestTelemetry[] {
  if (prev.some((item) => item.sequence === incoming.sequence)) return prev;
  const next = [...prev, incoming].sort((a, b) => a.sequence - b.sequence);
  return next.length > TELEMETRY_BUFFER_LIMIT
    ? next.slice(-TELEMETRY_BUFFER_LIMIT)
    : next;
}

export interface UseSimulationResult {
  simulation: SimulationDetail | null;
  recentTelemetry: LatestTelemetry[];
  loading: boolean;
  actionBusy: boolean;
  actionEventId: string | null;
  trackSoilAction: (commandId: string, type: SoilActionType) => void;
  cancelSoilAction: (commandId: string) => void;
  readingHighlights: ReadingHighlights;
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
  prefetchedSimulation?: SimulationDetail | null,
): UseSimulationResult {
  const [simulation, setSimulation] = useState<SimulationDetail | null>(null);
  const [recentTelemetry, setRecentTelemetry] = useState<LatestTelemetry[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [actionBusy, setActionBusy] = useState<boolean>(false);
  const [actionEventId, setActionEventId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retryableCommand, setRetryableCommand] =
    useState<RetryableCommandState | null>(null);
  const activeId = useRef(simulationId);
  const prefetchedRef = useRef(prefetchedSimulation ?? null);
  prefetchedRef.current = prefetchedSimulation ?? null;
  const selectionRevision = useRef(0);
  const lifecycleRevision = useRef(0);
  const snapshotRequest = useRef(0);
  const visibleSnapshotRequest = useRef(0);
  const hasSnapshot = useRef(false);
  const {
    trackSoilAction,
    cancelSoilAction,
    finishSoilAction,
    readingHighlights,
  } = useSoilReadingFeedback(
      simulationId,
      simulation?.simulation_id === simulationId
        ? simulation?.latest_telemetry
        : null,
    );

  const fetchSnapshot = useCallback(
    async (signal?: AbortSignal, quiet = false) => {
      if (!simulationId || activeId.current !== simulationId) return;
      const request = ++snapshotRequest.current;
      const revision = lifecycleRevision.current;
      const isCurrent = () =>
        !signal?.aborted &&
        activeId.current === simulationId &&
        request === snapshotRequest.current;
      if (!quiet) {
        visibleSnapshotRequest.current = request;
        setLoading(true);
      }
      try {
        const detail = await getSimulation(simulationId, signal);
        if (!isCurrent()) return;
        hasSnapshot.current = true;
        const lifecycleChanged = revision !== lifecycleRevision.current;
        setSimulation((prev) => {
          if (prev?.simulation_id !== detail.simulation_id) return detail;
          const lifecycle =
            lifecycleChanged ||
            (prev.status === "STOPPED" && detail.status !== "STOPPED") ||
            (prev.last_lifecycle_sequence ?? 0) >
              (detail.last_lifecycle_sequence ?? 0)
              ? prev
              : detail;
          const telemetry =
            (prev.latest_telemetry?.sequence ?? 0) >
            (detail.latest_telemetry?.sequence ?? 0)
              ? prev.latest_telemetry
              : detail.latest_telemetry;
          return { ...lifecycle, latest_telemetry: telemetry };
        });
        if (detail.latest_telemetry) {
          const snapshotTelemetry = detail.latest_telemetry;
          setRecentTelemetry((prev) =>
            appendTelemetrySample(prev, snapshotTelemetry),
          );
        }
        if (!quiet && !lifecycleChanged) setError(null);
      } catch (err) {
        if (!isCurrent() || quiet) return;
        setError(
          err instanceof Error
            ? err.message
            : "Không thể tải thông tin phiên mô phỏng.",
        );
      } finally {
        if (
          !quiet &&
          !signal?.aborted &&
          activeId.current === simulationId &&
          request === visibleSnapshotRequest.current
        ) {
          setLoading(false);
        }
      }
    },
    [simulationId],
  );

  useEffect(() => {
    activeId.current = simulationId;
    selectionRevision.current += 1;
    const prefetched =
      simulationId &&
      prefetchedRef.current &&
      prefetchedRef.current.simulation_id === simulationId
        ? prefetchedRef.current
        : null;
    setError(null);
    setActionBusy(false);
    setActionEventId(null);
    setRetryableCommand(null);
    if (!simulationId) {
      hasSnapshot.current = false;
      setSimulation(null);
      setRecentTelemetry([]);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    if (prefetched) {
      hasSnapshot.current = true;
      setSimulation((prev) => ({
        ...prefetched,
        latest_telemetry:
          prefetched.latest_telemetry ??
          (prev && prev.farm_id === prefetched.farm_id
            ? prev.latest_telemetry
            : null),
      }));
      setRecentTelemetry(
        prefetched.latest_telemetry ? [prefetched.latest_telemetry] : [],
      );
      setLoading(false);
      void fetchSnapshot(controller.signal, true);
    } else {
      hasSnapshot.current = false;
      setSimulation(null);
      setRecentTelemetry([]);
      void fetchSnapshot(controller.signal);
    }
    return () => {
      activeId.current = null;
      controller.abort();
    };
  }, [simulationId, fetchSnapshot]);

  const handleRealtimeEnvelope = useCallback(
    (envelope: RealtimeEnvelope) => {
      if (envelope.simulation_id !== activeId.current) return;
      const eventType = envelope.kind === "event" ? envelope.data.type : null;
      if (eventType === "ACTION_APPLIED" || eventType === "ACTION_FAILED") {
        const command = envelope.data.payload as {
          command_id?: unknown;
        } | null;
        const sequence = envelope.data.sequence;
        if (typeof command?.command_id === "string") {
          finishSoilAction(
            command.command_id,
            eventType === "ACTION_APPLIED" && typeof sequence === "number"
              ? sequence
              : null,
          );
        }
        setActionEventId(envelope.event_id);
        return;
      }
      if (
        envelope.kind === "run_update" ||
        eventType === "SIMULATION_STATUS_CHANGED" ||
        eventType === "COMMAND_FAILED"
      ) {
        lifecycleRevision.current += 1;
        if (!hasSnapshot.current) {
          // The event was persisted after an in-flight initial snapshot may have read.
          void fetchSnapshot();
        }
      }
      if (eventType === "COMMAND_FAILED") {
        const payload =
          (envelope.data.payload as Record<string, unknown> | undefined) ?? {};
        const code = typeof payload.code === "string" ? payload.code : "ERROR";
        const message =
          typeof payload.message === "string"
            ? payload.message
            : "Worker từ chối lệnh lifecycle.";
        setError(`${code}: ${message}`);
      }
      if (envelope.kind === "telemetry") {
        const data = envelope.data;
        const seq =
          typeof data.sequence === "number" ? data.sequence : Number.NaN;
        const sensors = data.sensors as SensorValues | undefined;
        if (!sensors || typeof data.simulated_time !== "string") {
          return;
        }
        const incomingTelemetry: LatestTelemetry = {
          event_id: envelope.event_id,
          sequence: Number.isFinite(seq) ? seq : 1,
          simulated_time: data.simulated_time,
          sensors,
        };
        setRecentTelemetry((prev) =>
          appendTelemetrySample(prev, incomingTelemetry),
        );
        setSimulation((prev) => {
          if (!prev || envelope.simulation_id !== prev.simulation_id) {
            return prev;
          }
          if (
            Number.isFinite(seq) &&
            prev.latest_telemetry &&
            seq <= prev.latest_telemetry.sequence
          ) {
            return prev;
          }
          return {
            ...prev,
            latest_telemetry: incomingTelemetry,
          };
        });
        return;
      }

      setSimulation((prev) => {
        if (!prev || envelope.simulation_id !== prev.simulation_id) {
          return prev;
        }

        if (envelope.kind === "run_update") {
          const data = envelope.data;
          const nextStatus =
            (data.status as ApiRunStatus | undefined) ?? prev.status;
          const nextReason =
            (data.stop_reason as StopReason | null | undefined) ??
            prev.stop_reason;
          return {
            ...prev,
            status: nextStatus,
            stop_reason: nextReason,
            pending_command_id: null,
            stopped_at:
              typeof data.stopped_at === "string"
                ? data.stopped_at
                : prev.stopped_at,
          };
        }

        if (envelope.kind === "event") {
          const data = envelope.data;
          const seq = typeof data.sequence === "number" ? data.sequence : null;
          const payload =
            (data.payload as Record<string, unknown> | undefined) ?? {};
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
    },
    [fetchSnapshot, finishSoilAction],
  );

  const handleConnected = useCallback(
    ({ isReconnect }: { isReconnect: boolean }) => {
      void fetchSnapshot(undefined, isReconnect);
    },
    [fetchSnapshot],
  );

  const { connectionState, wsError } = useSimulationStream({
    simulationId,
    onEvent: handleRealtimeEnvelope,
    onConnected: handleConnected,
  });

  const pendingCommandId = simulation?.pending_command_id;
  useEffect(() => {
    if (!pendingCommandId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      await fetchSnapshot(controller.signal, true);
      if (!controller.signal.aborted) timer = setTimeout(poll, 2000);
    };
    timer = setTimeout(poll, 2000);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [pendingCommandId, fetchSnapshot]);

  const dispatchLifecycle = useCallback(
    async (action: LifecycleActionKind, explicitCommandId?: string) => {
      if (!simulationId) return;
      const commandId = explicitCommandId ?? newCommandId();
      const revision = lifecycleRevision.current;
      const selection = selectionRevision.current;
      const isCurrent = () =>
        activeId.current === simulationId &&
        selection === selectionRevision.current;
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

        if (!isCurrent()) return;
        setRetryableCommand(null);
        if (revision === lifecycleRevision.current) {
          lifecycleRevision.current += 1;
          setSimulation((prev) =>
            prev?.simulation_id === simulationId
              ? {
                  ...prev,
                  status: res.status,
                  worker_id: res.worker_id,
                  pending_command_id: res.pending_command_id,
                  stop_reason: res.stop_reason ?? prev.stop_reason,
                }
              : prev,
          );
        }
        // The accepted response may precede or follow the Worker confirmation.
        void fetchSnapshot(undefined, true);
      } catch (err) {
        if (!isCurrent()) return;
        const message =
          err instanceof Error ? err.message : "Gửi lệnh điều khiển thất bại.";
        setError(message);
        if (
          err instanceof SimulationApiError &&
          err.status === 503 &&
          err.code === "BROKER_UNAVAILABLE"
        ) {
          setRetryableCommand({ action, commandId, message });
          void fetchSnapshot(undefined, true);
        }
      } finally {
        if (isCurrent()) setActionBusy(false);
      }
    },
    [simulationId, fetchSnapshot],
  );

  const reset = useCallback(async (): Promise<SimulationDetail | null> => {
    if (!simulationId) return null;
    const selection = selectionRevision.current;
    const isCurrent = () =>
      activeId.current === simulationId &&
      selection === selectionRevision.current;
    setActionBusy(true);
    setError(null);
    try {
      const created = await resetSimulation(simulationId);
      if (!isCurrent()) return null;
      setRetryableCommand(null);
      setSimulation(created);
      setRecentTelemetry(
        created.latest_telemetry ? [created.latest_telemetry] : [],
      );
      onResetCreated?.(created);
      return created;
    } catch (err) {
      if (!isCurrent()) return null;
      setError(
        err instanceof Error
          ? err.message
          : "Không thể đặt lại phiên mô phỏng.",
      );
      return null;
    } finally {
      if (isCurrent()) setActionBusy(false);
    }
  }, [simulationId, onResetCreated]);

  const resolvedSimulation =
    simulation?.simulation_id === simulationId
      ? simulation
      : prefetchedSimulation?.simulation_id === simulationId
        ? {
            ...prefetchedSimulation,
            latest_telemetry:
              prefetchedSimulation.latest_telemetry ??
              (simulation?.farm_id === prefetchedSimulation.farm_id
                ? simulation.latest_telemetry
                : null),
          }
        : null;

  return {
    simulation: resolvedSimulation,
    recentTelemetry:
      simulation?.simulation_id === simulationId
        ? recentTelemetry
        : resolvedSimulation?.latest_telemetry
          ? [resolvedSimulation.latest_telemetry]
          : EMPTY_TELEMETRY,
    loading,
    actionBusy,
    actionEventId,
    trackSoilAction,
    cancelSoilAction,
    readingHighlights,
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
