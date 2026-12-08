// F3 Simulation Lifecycle and Worker API clients.
// # TODO(F1-integration): Delegate HTTP fetch and error envelope parsing to
// src/lib/api-client.ts once F1 delivers the shared HTTP client.

import type {
  SimulationCommandAccepted,
  SimulationDetail,
  SimulationListResult,
  WorkerListResult,
} from "./types";

export class SimulationApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    details?: unknown;
    requestId?: string | null;
  }) {
    super(params.message);
    this.name = "SimulationApiError";
    this.status = params.status;
    this.code = params.code;
    this.details = params.details ?? null;
    this.requestId = params.requestId ?? null;
  }
}

export function resolveApiBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_URL?.trim();
  return (raw && raw.length > 0 ? raw : "http://localhost:8000").replace(
    /\/+$/,
    "",
  );
}

export function newCommandId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    const v = ch === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const url = `${resolveApiBaseUrl()}${path}`;
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Accept", "application/json");

  const response = await fetch(url, {
    ...init,
    headers,
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    if (
      parsed &&
      typeof parsed === "object" &&
      "error" in parsed &&
      parsed.error &&
      typeof parsed.error === "object"
    ) {
      const errObj = parsed.error as Record<string, unknown>;
      const reqId =
        "request_id" in parsed && typeof parsed.request_id === "string"
          ? parsed.request_id
          : null;
      throw new SimulationApiError({
        status: response.status,
        code: typeof errObj.code === "string" ? errObj.code : "API_ERROR",
        message:
          typeof errObj.message === "string"
            ? errObj.message
            : `HTTP ${response.status}`,
        details: errObj.details,
        requestId: reqId,
      });
    }
    throw new SimulationApiError({
      status: response.status,
      code: `HTTP_${response.status}`,
      message: text || `Request failed with status ${response.status}`,
    });
  }

  return parsed as T;
}

export async function createFarmSimulation(
  farmId: string,
  options?: {
    commandId?: string;
    simulatedTime?: string;
    signal?: AbortSignal;
  },
): Promise<SimulationCommandAccepted> {
  const body: Record<string, unknown> = {
    command_id: options?.commandId ?? newCommandId(),
  };
  if (options?.simulatedTime) {
    body.simulated_time = options.simulatedTime;
  }
  return requestJson<SimulationCommandAccepted>(
    `/api/farms/${encodeURIComponent(farmId)}/simulations`,
    {
      method: "POST",
      body: JSON.stringify(body),
      signal: options?.signal,
    },
  );
}

export async function listFarmSimulations(
  farmId: string,
  options?: { limit?: number; offset?: number; signal?: AbortSignal },
): Promise<SimulationListResult> {
  const search = new URLSearchParams();
  if (options?.limit !== undefined) search.set("limit", String(options.limit));
  if (options?.offset !== undefined) {
    search.set("offset", String(options.offset));
  }
  const qs = search.toString();
  const raw = await requestJson<{
    items: Array<{
      id?: string;
      simulation_id?: string;
      status: SimulationListResult["items"][number]["status"];
      created_at: string;
    }>;
    total: number;
    limit: number;
    offset: number;
  }>(
    `/api/farms/${encodeURIComponent(farmId)}/simulations${qs ? `?${qs}` : ""}`,
    { signal: options?.signal },
  );
  return {
    ...raw,
    items: raw.items.map((item) => ({
      simulation_id: item.simulation_id ?? item.id ?? "",
      status: item.status,
      created_at: item.created_at,
    })),
  };
}

export async function getSimulation(
  simulationId: string,
  signal?: AbortSignal,
): Promise<SimulationDetail> {
  return requestJson<SimulationDetail>(
    `/api/simulations/${encodeURIComponent(simulationId)}`,
    { signal },
  );
}

export async function startSimulation(
  simulationId: string,
  options?: { commandId?: string; simulatedTime?: string },
): Promise<SimulationCommandAccepted> {
  const body: Record<string, unknown> = {
    command_id: options?.commandId ?? newCommandId(),
  };
  if (options?.simulatedTime) {
    body.simulated_time = options.simulatedTime;
  }
  return requestJson<SimulationCommandAccepted>(
    `/api/simulations/${encodeURIComponent(simulationId)}/start`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export async function pauseSimulation(
  simulationId: string,
  commandId?: string,
): Promise<SimulationCommandAccepted> {
  return requestJson<SimulationCommandAccepted>(
    `/api/simulations/${encodeURIComponent(simulationId)}/pause`,
    {
      method: "POST",
      body: JSON.stringify({ command_id: commandId ?? newCommandId() }),
    },
  );
}

export async function resumeSimulation(
  simulationId: string,
  commandId?: string,
): Promise<SimulationCommandAccepted> {
  return requestJson<SimulationCommandAccepted>(
    `/api/simulations/${encodeURIComponent(simulationId)}/resume`,
    {
      method: "POST",
      body: JSON.stringify({ command_id: commandId ?? newCommandId() }),
    },
  );
}

export async function stopSimulation(
  simulationId: string,
  commandId?: string,
): Promise<SimulationCommandAccepted> {
  return requestJson<SimulationCommandAccepted>(
    `/api/simulations/${encodeURIComponent(simulationId)}/stop`,
    {
      method: "POST",
      body: JSON.stringify({ command_id: commandId ?? newCommandId() }),
    },
  );
}

export async function resetSimulation(
  simulationId: string,
  options?: { simulatedTime?: string },
): Promise<SimulationDetail> {
  const body: Record<string, unknown> = {};
  if (options?.simulatedTime) {
    body.simulated_time = options.simulatedTime;
  }
  return requestJson<SimulationDetail>(
    `/api/simulations/${encodeURIComponent(simulationId)}/reset`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export async function listWorkers(options?: {
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}): Promise<WorkerListResult> {
  const search = new URLSearchParams();
  if (options?.limit !== undefined) search.set("limit", String(options.limit));
  if (options?.offset !== undefined) {
    search.set("offset", String(options.offset));
  }
  const qs = search.toString();
  return requestJson<WorkerListResult>(`/api/workers${qs ? `?${qs}` : ""}`, {
    signal: options?.signal,
  });
}
