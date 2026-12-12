import { apiRequest } from "@/lib/api-client";
import { vietnamDateTimeLocalToUtc } from "@/lib/vietnam-time";

export type Run = { id: string; status: string; created_at: string };
export type RunPage = { items: Run[]; total: number };
export type History = {
  simulation_id: string;
  sensor_readings: {
    event_id: string;
    sequence: number;
    simulated_time: string;
    received_at: string;
    sensors: Record<string, number>;
  }[];
  commands: {
    command_id: string;
    type: string;
    status: string;
    created_at: string;
  }[];
};

export function getRuns(farmId: string, offset: number, signal: AbortSignal) {
  return apiRequest<RunPage>(
    `/api/farms/${encodeURIComponent(farmId)}/simulations?limit=50&offset=${offset}`,
    { signal },
  );
}

export function getHistory(
  runId: string,
  offset: number,
  from: string,
  to: string,
  signal: AbortSignal,
  options?: { limit?: number; newestReadingsFirst?: boolean },
) {
  const params = new URLSearchParams({
    limit: String(options?.limit ?? 20),
    offset: String(offset),
  });
  if (options?.newestReadingsFirst) params.set("newest_readings_first", "true");
  if (from) params.set("from", vietnamDateTimeLocalToUtc(from));
  if (to) params.set("to", vietnamDateTimeLocalToUtc(to));
  return apiRequest<History>(
    `/api/simulations/${encodeURIComponent(runId)}/history?${params}`,
    { signal },
  );
}
