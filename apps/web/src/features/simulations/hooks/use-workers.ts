"use client";

import { useCallback, useEffect, useState } from "react";
import { listWorkers } from "../api";
import type { WorkerNodeInfo } from "../types";

export interface UseWorkersResult {
  workers: WorkerNodeInfo[];
  loading: boolean;
  isLive: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

export function useWorkers(options?: {
  pollIntervalMs?: number;
  enabled?: boolean;
}): UseWorkersResult {
  const enabled = options?.enabled ?? true;
  const pollIntervalMs = options?.pollIntervalMs ?? 5000;

  const [workers, setWorkers] = useState<WorkerNodeInfo[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [isLive, setIsLive] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    if (typeof fetch !== "function") {
      return;
    }
    setLoading(true);
    try {
      const result = await listWorkers({ limit: 100, offset: 0, signal });
      if (signal?.aborted) return;
      setWorkers(result.items);
      setIsLive(true);
      setError(null);
    } catch (err) {
      if (signal?.aborted) return;
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setError(
        err instanceof Error ? err.message : "Không kết nối được API Workers.",
      );
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    void load(controller.signal);

    const timer = setInterval(() => {
      void load(controller.signal);
    }, pollIntervalMs);

    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [enabled, pollIntervalMs, load]);

  return {
    workers,
    loading,
    isLive,
    error,
    refresh: () => load(),
  };
}
