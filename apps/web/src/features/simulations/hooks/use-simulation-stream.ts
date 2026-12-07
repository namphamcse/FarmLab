"use client";

import { useEffect, useRef, useState } from "react";
import {
  ManagedWebSocket,
  buildSimulationWsUrl,
  type WsConnectionState,
} from "@/lib/websocket";
import type { RealtimeEnvelope } from "../types";

const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export class EventIdLruSet {
  private readonly maxSize: number;
  private readonly seen = new Set<string>();

  constructor(maxSize = 512) {
    this.maxSize = maxSize;
  }

  /** Returns true if `eventId` is new (and records it); false if already seen. */
  addIfNew(eventId: string): boolean {
    if (this.seen.has(eventId)) {
      // Refresh LRU insertion order
      this.seen.delete(eventId);
      this.seen.add(eventId);
      return false;
    }
    if (this.seen.size >= this.maxSize) {
      const oldest = this.seen.values().next().value;
      if (oldest !== undefined) {
        this.seen.delete(oldest);
      }
    }
    this.seen.add(eventId);
    return true;
  }

  clear(): void {
    this.seen.clear();
  }
}

function isRealtimeEnvelope(value: unknown): value is RealtimeEnvelope {
  if (!value || typeof value !== "object") {
    return false;
  }
  const obj = value as Record<string, unknown>;
  return (
    typeof obj.event_id === "string" &&
    typeof obj.kind === "string" &&
    typeof obj.data === "object" &&
    obj.data !== null
  );
}

export interface UseSimulationStreamParams {
  simulationId: string | null;
  onEvent: (envelope: RealtimeEnvelope) => void;
  onReconnected?: () => void;
}

export function useSimulationStream({
  simulationId,
  onEvent,
  onReconnected,
}: UseSimulationStreamParams): {
  connectionState: WsConnectionState;
  wsError: string | null;
} {
  const [connectionState, setConnectionState] =
    useState<WsConnectionState>("idle");
  const [wsError, setWsError] = useState<string | null>(null);

  const onEventRef = useRef(onEvent);
  const onReconnectedRef = useRef(onReconnected);
  const dedupRef = useRef(new EventIdLruSet(512));

  useEffect(() => {
    onEventRef.current = onEvent;
    onReconnectedRef.current = onReconnected;
  });

  useEffect(() => {
    dedupRef.current.clear();

    if (!simulationId || !UUID_REGEX.test(simulationId.trim())) {
      setConnectionState("idle");
      setWsError(null);
      return;
    }

    const normalizedId = simulationId.trim();
    const client = new ManagedWebSocket({
      url: buildSimulationWsUrl(normalizedId),
      onStateChange: (next) => {
        setConnectionState(next);
        if (next === "connected") {
          setWsError(null);
        }
      },
      onOpen: ({ isReconnect }) => {
        if (isReconnect) {
          onReconnectedRef.current?.();
        }
      },
      onMessage: (raw) => {
        if (!isRealtimeEnvelope(raw)) {
          return;
        }
        if (raw.simulation_id !== normalizedId) {
          return;
        }
        if (!dedupRef.current.addIfNew(raw.event_id)) {
          return;
        }
        onEventRef.current(raw);
      },
      onError: (msg) => {
        setWsError(msg);
      },
    });

    client.connect();
    return () => {
      client.close();
    };
  }, [simulationId]);

  return { connectionState, wsError };
}
