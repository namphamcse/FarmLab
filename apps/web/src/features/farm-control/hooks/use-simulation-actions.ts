"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActionClientError,
  defaultActionTransport,
  type ActionTransport,
} from "../api";
import type { ActionCommandRecord, CreateActionRequest } from "../types";

export interface UseSimulationActionsOptions {
  simulationId?: string;
  transport?: ActionTransport;
  pollIntervalMs?: number;
  onCommandUpdated?: (command: ActionCommandRecord) => void;
}

function isWorkerOutcome(record: ActionCommandRecord | undefined) {
  return (
    record?.status === "applied" ||
    (record?.status === "failed" &&
      (record.failure_source === "worker" ||
        record.failure_source === "worker_lost"))
  );
}

function reconcileCommand(
  record: ActionCommandRecord,
  previous: ActionCommandRecord | undefined,
) {
  // A publish response or an older list request can arrive after the Worker result.
  if (
    previous &&
    (isWorkerOutcome(previous) ||
      (record.status === "pending_publish" && previous.status === "queued"))
  )
    return previous;
  return record;
}

export function useSimulationActions({
  simulationId,
  transport = defaultActionTransport,
  pollIntervalMs = 2000,
  onCommandUpdated,
}: UseSimulationActionsOptions) {
  const [commands, setCommands] = useState<ActionCommandRecord[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const pendingRequestsRef = useRef<Map<string, CreateActionRequest>>(
    new Map(),
  );
  const knownCommands = useRef(new Map<string, ActionCommandRecord>());
  const epochRef = useRef(0);

  const notifyCommand = useCallback(
    (record: ActionCommandRecord) => {
      const previous = knownCommands.current.get(record.command_id);
      knownCommands.current.set(record.command_id, record);
      if (previous?.status !== record.status) onCommandUpdated?.(record);
    },
    [onCommandUpdated],
  );

  const upsertCommand = useCallback(
    (record: ActionCommandRecord) => {
      const previous = knownCommands.current.get(record.command_id);
      if (previous && isWorkerOutcome(previous)) return previous;
      setCommands((prev) => {
        const idx = prev.findIndex(
          (item) => item.command_id === record.command_id,
        );
        return idx === -1
          ? [record, ...prev]
          : prev.map((item, i) => (i === idx ? record : item));
      });
      notifyCommand(record);
      return record;
    },
    [notifyCommand],
  );

  const refresh = useCallback(async () => {
    if (!simulationId) return;
    const startEpoch = ++epochRef.current;
    try {
      const records: ActionCommandRecord[] = [];
      while (true) {
        const result = await transport.listActions(simulationId, {
          limit: 100,
          offset: records.length,
        });
        if (startEpoch !== epochRef.current) return;
        records.push(...result.items);
        if (!result.items.length || records.length >= result.total) break;
      }
      // API returns ascending created_at; display newest first in the control panel.
      const ordered = records
        .map((record) =>
          reconcileCommand(
            record,
            knownCommands.current.get(record.command_id),
          ),
        )
        .reverse();
      setCommands((prev) => {
        const remoteIds = new Set(ordered.map((item) => item.command_id));
        const localUnsynced = prev.filter(
          (item) =>
            item.simulation_id === simulationId &&
            !remoteIds.has(item.command_id) &&
            (item.status === "pending_publish" ||
              item.status === "queued" ||
              (item.status === "failed" && item.failure_source === "publish")),
        );
        return [...localUnsynced, ...ordered];
      });
      for (const record of ordered) notifyCommand(record);
    } catch (err) {
      if (startEpoch === epochRef.current && err instanceof ActionClientError) {
        setErrorMessage(err.message);
      }
    }
  }, [simulationId, transport, notifyCommand]);

  useEffect(() => {
    if (!simulationId) {
      setCommands([]);
      return;
    }
    void refresh();
  }, [simulationId, refresh]);

  const hasPendingCommands = useMemo(
    () =>
      commands.some(
        (cmd) => cmd.status === "pending_publish" || cmd.status === "queued",
      ),
    [commands],
  );

  useEffect(() => {
    if (!simulationId || !hasPendingCommands || pollIntervalMs <= 0) return;
    let cancelled = false;
    let timer = setTimeout(poll, pollIntervalMs);
    async function poll() {
      await refresh();
      if (!cancelled) timer = setTimeout(poll, pollIntervalMs);
    }
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [simulationId, hasPendingCommands, pollIntervalMs, refresh]);

  const dispatchCommand = useCallback(
    async (
      request: CreateActionRequest,
    ): Promise<ActionCommandRecord | null> => {
      if (!simulationId) return null;
      epochRef.current += 1;
      setSubmitting(true);
      setErrorMessage(null);
      pendingRequestsRef.current.set(request.command_id, request);
      const optimistic: ActionCommandRecord = {
        command_id: request.command_id,
        simulation_id: simulationId,
        type: request.type,
        payload: request.payload as unknown as Record<string, unknown>,
        status: "pending_publish",
        created_at: new Date().toISOString(),
        finished_at: null,
        failure_source: null,
        error_code: null,
        error_message: null,
      };
      upsertCommand(optimistic);

      try {
        const accepted = await transport.submitAction(simulationId, request);
        return upsertCommand(
          reconcileCommand(
            accepted,
            knownCommands.current.get(request.command_id),
          ),
        );
      } catch (err) {
        const previous = knownCommands.current.get(request.command_id);
        if (previous && isWorkerOutcome(previous)) return previous;
        const apiError = err instanceof ActionClientError ? err : null;
        const message =
          apiError?.message ??
          "Không nhận được phản hồi khi gửi lệnh. Bạn có thể thử lại.";
        const canRetry =
          !apiError ||
          (apiError.status === 503 && apiError.code !== "WORKER_OFFLINE");
        const failed: ActionCommandRecord = {
          ...optimistic,
          status: "failed",
          finished_at: new Date().toISOString(),
          failure_source: canRetry ? "publish" : null,
          error_code: apiError?.code ?? null,
          error_message: message,
        };
        setErrorMessage(message);
        if (canRetry) {
          upsertCommand(failed);
        } else {
          epochRef.current += 1;
          setCommands((prev) =>
            prev.filter((item) => item.command_id !== request.command_id),
          );
          notifyCommand(failed);
        }
        return null;
      } finally {
        setSubmitting(false);
      }
    },
    [simulationId, transport, upsertCommand, notifyCommand],
  );

  const retryCommand = useCallback(
    async (
      command: ActionCommandRecord,
    ): Promise<ActionCommandRecord | null> => {
      const cached = pendingRequestsRef.current.get(command.command_id);
      const request: CreateActionRequest =
        cached ??
        ({
          command_id: command.command_id,
          type: command.type,
          payload: command.payload,
        } as unknown as CreateActionRequest);
      return dispatchCommand(request);
    },
    [dispatchCommand],
  );

  return {
    commands,
    submitting,
    errorMessage,
    dispatchCommand,
    retryCommand,
    refresh,
    clearError: () => setErrorMessage(null),
  };
}
