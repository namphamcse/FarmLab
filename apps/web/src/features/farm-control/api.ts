import type {
  ActionCommandListResponse,
  ActionCommandRecord,
  ApiErrorEnvelope,
  CreateActionRequest,
} from "./types";

export interface ActionTransport {
  submitAction: (
    simulationId: string,
    request: CreateActionRequest,
  ) => Promise<ActionCommandRecord>;
  listActions: (
    simulationId: string,
    options?: { limit?: number; offset?: number },
  ) => Promise<ActionCommandListResponse>;
}

export class ActionClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: Record<string, unknown>;

  constructor(
    message: string,
    options: {
      status: number;
      code: string;
      requestId?: string | null;
      details?: Record<string, unknown>;
    },
  ) {
    super(message);
    this.name = "ActionClientError";
    this.status = options.status;
    this.code = options.code;
    this.requestId = options.requestId ?? null;
    this.details = options.details ?? {};
  }
}

const DEFAULT_API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function buildBaseUrl(baseUrl?: string): string {
  return (baseUrl ?? DEFAULT_API_BASE).replace(/\/+$/, "");
}

async function parseErrorResponse(
  response: Response,
): Promise<ActionClientError> {
  try {
    const body = (await response.json()) as Partial<ApiErrorEnvelope>;
    if (body && body.error) {
      return new ActionClientError(body.error.message ?? response.statusText, {
        status: response.status,
        code: body.error.code ?? "API_ERROR",
        requestId: body.request_id ?? null,
        details: body.error.details ?? {},
      });
    }
  } catch {
    // Fall back to status text when body is not JSON.
  }
  return new ActionClientError(
    response.statusText || "Không thể kết nối máy chủ điều khiển.",
    {
      status: response.status,
      code: "HTTP_ERROR",
    },
  );
}

export function createActionApiClient(options?: {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}): ActionTransport {
  const baseUrl = buildBaseUrl(options?.baseUrl);
  const fetchFn: typeof fetch = options?.fetchImpl ?? ((...args) => fetch(...args));

  return {
    async submitAction(
      simulationId: string,
      request: CreateActionRequest,
    ): Promise<ActionCommandRecord> {
      const response = await fetchFn(
        `${baseUrl}/api/simulations/${encodeURIComponent(simulationId)}/actions`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(request),
        },
      );
      if (!response.ok) {
        throw await parseErrorResponse(response);
      }
      return (await response.json()) as ActionCommandRecord;
    },

    async listActions(
      simulationId: string,
      params?: { limit?: number; offset?: number },
    ): Promise<ActionCommandListResponse> {
      const search = new URLSearchParams();
      if (params?.limit !== undefined) {
        search.set("limit", String(params.limit));
      }
      if (params?.offset !== undefined) {
        search.set("offset", String(params.offset));
      }
      const query = search.toString();
      const url = `${baseUrl}/api/simulations/${encodeURIComponent(simulationId)}/actions${query ? `?${query}` : ""}`;
      const response = await fetchFn(url, { method: "GET" });
      if (!response.ok) {
        throw await parseErrorResponse(response);
      }
      return (await response.json()) as ActionCommandListResponse;
    },
  };
}

export const defaultActionTransport = createActionApiClient();
