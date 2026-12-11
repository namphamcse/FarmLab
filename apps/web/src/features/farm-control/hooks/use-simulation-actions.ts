"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActionClientError, defaultActionTransport, type ActionTransport } from "../api";
import type { ActionCommandRecord, CreateActionRequest } from "../types";

export interface UseSimulationActionsOptions {
  simulationId?: string;
  transport?: ActionTransport;
  pollIntervalMs?: number;
  onCommandUpdated?: (command: ActionCommandRecord) => void;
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
  const pendingRequestsRef = useRef<Map<string, CreateActionRequest>>(new Map());
  const prevStatusesRef = useRef<Map<string, string>>(new Map());
  const epochRef = useRef(0);

  const upsertCommand = useCallback(
    (record: ActionCommandRecord) => {
      epochRef.current += 1;
      setCommands((prev) => {
        const idx = prev.findIndex((item) => item.command_id === record.command_id);
        return idx === -1
          ? [record, ...prev]
          : prev.map((item, i) => (i === idx ? record : item));
      });
      const prevStatus = prevStatusesRef.current.get(record.command_id);
      if (prevStatus !== record.status) {
        prevStatusesRef.current.set(record.command_id, record.status);
        onCommandUpdated?.(record);
      }
    },
    [onCommandUpdated],
  );

  const refresh = useCallback(async () => {
    if (!simulationId) return;
    const startEpoch = epochRef.current;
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
      const ordered = [...records].reverse();
      setCommands((prev) => {
        const remoteIds = new Set(ordered.map((item) => item.command_id));
        const localUnsynced = prev.filter(
          (item) =>
            !remoteIds.has(item.command_id) &&
            (item.status === "pending_publish" ||
              (item.status === "failed" && item.failure_source === "publish")),
        );
        return [...localUnsynced, ...ordered];
      });
      for (const record of records) {
        const prevStatus = prevStatusesRef.current.get(record.command_id);
        if (prevStatus !== record.status) {
          prevStatusesRef.current.set(record.command_id, record.status);
          onCommandUpdated?.(record);
        }
      }
    } catch (err) {
      if (err instanceof ActionClientError) {
        setErrorMessage(err.message);
      }
    }
  }, [simulationId, transport, onCommandUpdated]);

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
    const timer = setInterval(() => {
      void refresh();
    }, pollIntervalMs);
    return () => clearInterval(timer);
  }, [simulationId, hasPendingCommands, pollIntervalMs, refresh]);

  const dispatchCommand = useCallback(
    async (request: CreateActionRequest): Promise<ActionCommandRecord | null> => {
      if (!simulationId) return null;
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
        upsertCommand(accepted);
        return accepted;
      } catch (err) {
        if (err instanceof ActionClientError) {
          setErrorMessage(err.message);
          if (err.status === 503) {
            upsertCommand({
              ...optimistic,
              status: "failed",
              finished_at: new Date().toISOString(),
              failure_source: "publish",
              error_code: err.code,
              error_message: err.message,
            });
          } else {
            epochRef.current += 1;
            setCommands((prev) =>
              prev.filter((item) => item.command_id !== request.command_id),
            );
          }
        } else {
          setErrorMessage("Không thể gửi lệnh điều khiển tới máy chủ.");
        }
        return null;
      } finally {
        setSubmitting(false);
      }
    },
    [simulationId, transport, upsertCommand],
  );

  const retryCommand = useCallback(
    async (command: ActionCommandRecord): Promise<ActionCommandRecord | null> => {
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
