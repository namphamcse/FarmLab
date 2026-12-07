// Shared realtime WebSocket transport with exponential backoff reconnect (owner: F3).

export type WsConnectionState =
  | "idle"
  | "connecting"
  | "connected"
  | "reconnecting"
  | "closed";

export interface ManagedWebSocketOptions {
  url: string;
  initialBackoffMs?: number;
  maxBackoffMs?: number;
  onOpen?: (info: { isReconnect: boolean }) => void;
  onMessage?: (data: unknown) => void;
  onStateChange?: (state: WsConnectionState) => void;
  onError?: (message: string) => void;
}

export function resolveWsBaseUrl(): string {
  const configuredWs = process.env.NEXT_PUBLIC_WS_URL?.trim();
  if (configuredWs) {
    return configuredWs.replace(/\/+$/, "");
  }
  const configuredApi = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (configuredApi) {
    return configuredApi
      .replace(/^https:\/\//i, "wss://")
      .replace(/^http:\/\//i, "ws://")
      .replace(/\/+$/, "");
  }
  return "ws://localhost:8000";
}

export function buildSimulationWsUrl(simulationId: string): string {
  return `${resolveWsBaseUrl()}/ws/simulations/${encodeURIComponent(simulationId)}`;
}

export class ManagedWebSocket {
  private readonly options: Required<
    Pick<ManagedWebSocketOptions, "url" | "initialBackoffMs" | "maxBackoffMs">
  > &
    ManagedWebSocketOptions;

  private socket: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private currentBackoffMs: number;
  private hasConnectedOnce = false;
  private closedByCaller = false;

  constructor(options: ManagedWebSocketOptions) {
    const initialBackoffMs = options.initialBackoffMs ?? 1000;
    const maxBackoffMs = options.maxBackoffMs ?? 15000;
    this.options = {
      ...options,
      initialBackoffMs,
      maxBackoffMs,
    };
    this.currentBackoffMs = initialBackoffMs;
  }

  connect(): void {
    if (typeof WebSocket === "undefined") {
      return;
    }
    this.closedByCaller = false;
    this.openSocket(false);
  }

  close(): void {
    this.closedByCaller = true;
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.socket !== null) {
      try {
        this.socket.onopen = null;
        this.socket.onmessage = null;
        this.socket.onerror = null;
        this.socket.onclose = null;
        this.socket.close();
      } catch {
        // Ignore close errors on teardown.
      }
      this.socket = null;
    }
    this.options.onStateChange?.("closed");
  }

  private openSocket(isRetry: boolean): void {
    if (this.closedByCaller) {
      return;
    }
    this.options.onStateChange?.(isRetry ? "reconnecting" : "connecting");

    let ws: WebSocket;
    try {
      ws = new WebSocket(this.options.url);
    } catch (err) {
      this.options.onError?.(
        err instanceof Error ? err.message : "Failed to construct WebSocket.",
      );
      this.scheduleReconnect();
      return;
    }

    this.socket = ws;

    ws.onopen = () => {
      if (this.closedByCaller) {
        ws.close();
        return;
      }
      const isReconnect = this.hasConnectedOnce;
      this.hasConnectedOnce = true;
      this.currentBackoffMs = this.options.initialBackoffMs;
      this.options.onStateChange?.("connected");
      this.options.onOpen?.({ isReconnect });
    };

    ws.onmessage = (event: MessageEvent) => {
      if (typeof event.data !== "string") {
        return;
      }
      try {
        const parsed: unknown = JSON.parse(event.data);
        this.options.onMessage?.(parsed);
      } catch {
        // Ignore non-JSON frames.
      }
    };

    ws.onerror = () => {
      this.options.onError?.("Kết nối WebSocket gặp sự cố, đang tự động thử lại...");
    };

    ws.onclose = () => {
      this.socket = null;
      if (!this.closedByCaller) {
        this.scheduleReconnect();
      }
    };
  }

  private scheduleReconnect(): void {
    if (this.closedByCaller || this.reconnectTimer !== null) {
      return;
    }
    this.options.onStateChange?.("reconnecting");
    const delay = this.currentBackoffMs;
    this.currentBackoffMs = Math.min(
      this.currentBackoffMs * 2,
      this.options.maxBackoffMs,
    );
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.openSocket(true);
    }, delay);
  }
}
