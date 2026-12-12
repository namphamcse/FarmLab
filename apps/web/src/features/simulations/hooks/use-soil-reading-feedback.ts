import { useCallback, useEffect, useRef, useState } from "react";
import type { SoilActionType } from "@/features/farm-control/types";
import type { LatestTelemetry, SensorValues } from "../types";

const sensorsByAction = {
  IRRIGATE: ["soil_moisture_percent"],
  FERTILIZE: ["nitrogen_mg_kg", "phosphorus_mg_kg", "potassium_mg_kg"],
} as const satisfies Record<SoilActionType, readonly (keyof SensorValues)[]>;

const ACTION_TRACKING_TTL_MS = 30_000;

export type ReadingHighlights = Partial<Record<keyof SensorValues, string>>;

type SubmittedAction = {
  type: SoilActionType;
  before: SensorValues;
  timer: ReturnType<typeof setTimeout>;
};
type ConfirmedAction = {
  type: SoilActionType;
  before: SensorValues;
  sequence: number;
  expiresAt: number;
};

export function useSoilReadingFeedback(
  simulationId: string | null,
  telemetry: LatestTelemetry | null | undefined,
  actionTtlMs = ACTION_TRACKING_TTL_MS,
) {
  const submitted = useRef(new Map<string, SubmittedAction>());
  const [confirmed, setConfirmed] = useState<ConfirmedAction[]>([]);
  const [readingHighlights, setReadingHighlights] = useState<ReadingHighlights>(
    {},
  );

  const clearSubmitted = useCallback(() => {
    for (const entry of submitted.current.values()) {
      clearTimeout(entry.timer);
    }
    submitted.current.clear();
  }, []);

  useEffect(() => {
    clearSubmitted();
    setConfirmed([]);
    setReadingHighlights({});
    return clearSubmitted;
  }, [simulationId, clearSubmitted]);

  const cancelSoilAction = useCallback((commandId: string) => {
    const existing = submitted.current.get(commandId);
    if (!existing) return;
    clearTimeout(existing.timer);
    submitted.current.delete(commandId);
  }, []);

  function trackSoilAction(commandId: string, type: SoilActionType) {
    cancelSoilAction(commandId);
    if (!telemetry) return;
    const timer = setTimeout(() => {
      submitted.current.delete(commandId);
    }, actionTtlMs);
    submitted.current.set(commandId, {
      type,
      before: telemetry.sensors,
      timer,
    });
  }

  const finishSoilAction = useCallback(
    (commandId: string, appliedSequence: number | null) => {
      const action = submitted.current.get(commandId);
      if (!action) return;
      clearTimeout(action.timer);
      submitted.current.delete(commandId);
      if (appliedSequence !== null) {
        setConfirmed((current) => [
          ...current,
          {
            type: action.type,
            before: action.before,
            sequence: appliedSequence,
            expiresAt: Date.now() + actionTtlMs,
          },
        ]);
      }
    },
    [actionTtlMs],
  );

  useEffect(() => {
    if (!confirmed.length) return;
    const now = Date.now();
    const earliestExpiry = Math.min(...confirmed.map((item) => item.expiresAt));
    const delay = Math.max(0, earliestExpiry - now);
    const timer = setTimeout(() => {
      const cutoff = Date.now();
      setConfirmed((current) =>
        current.filter((item) => item.expiresAt > cutoff),
      );
    }, delay);
    return () => clearTimeout(timer);
  }, [confirmed]);

  useEffect(() => {
    if (!telemetry || !confirmed.length) return;
    const now = Date.now();
    const active = confirmed.filter(({ expiresAt }) => expiresAt > now);
    const ready = active.filter(({ sequence }) => telemetry.sequence > sequence);
    if (!ready.length) {
      if (active.length !== confirmed.length) setConfirmed(active);
      return;
    }
    const changed: ReadingHighlights = {};
    for (const { type, before } of ready) {
      for (const key of sensorsByAction[type]) {
        // The soil and nutrient readouts show one decimal place.
        if (
          Math.round(before[key] * 10) !==
          Math.round(telemetry.sensors[key] * 10)
        ) {
          changed[key] = telemetry.event_id;
        }
      }
    }
    setConfirmed(active.filter(({ sequence }) => telemetry.sequence <= sequence));
    if (Object.keys(changed).length) {
      setReadingHighlights((current) => ({ ...current, ...changed }));
    }
  }, [confirmed, telemetry]);

  useEffect(() => {
    if (!Object.keys(readingHighlights).length) return;
    const timer = setTimeout(() => setReadingHighlights({}), 1300);
    return () => clearTimeout(timer);
  }, [readingHighlights]);

  return {
    trackSoilAction,
    cancelSoilAction,
    finishSoilAction,
    readingHighlights,
  };
}
