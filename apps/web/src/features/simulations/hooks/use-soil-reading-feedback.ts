import { useCallback, useEffect, useRef, useState } from "react";
import type { SoilActionType } from "@/features/farm-control/types";
import type { LatestTelemetry, SensorValues } from "../types";

const sensorsByAction = {
  IRRIGATE: ["soil_moisture_percent"],
  FERTILIZE: ["nitrogen_mg_kg", "phosphorus_mg_kg", "potassium_mg_kg"],
} as const satisfies Record<SoilActionType, readonly (keyof SensorValues)[]>;

export type ReadingHighlights = Partial<Record<keyof SensorValues, string>>;

type SubmittedAction = { type: SoilActionType; before: SensorValues };
type ConfirmedAction = SubmittedAction & { sequence: number };

export function useSoilReadingFeedback(
  simulationId: string | null,
  telemetry: LatestTelemetry | null | undefined,
) {
  const submitted = useRef(new Map<string, SubmittedAction>());
  const [confirmed, setConfirmed] = useState<ConfirmedAction[]>([]);
  const [readingHighlights, setReadingHighlights] = useState<ReadingHighlights>(
    {},
  );

  useEffect(() => {
    submitted.current.clear();
    setConfirmed([]);
    setReadingHighlights({});
  }, [simulationId]);

  function trackSoilAction(commandId: string, type: SoilActionType) {
    if (telemetry) {
      submitted.current.set(commandId, { type, before: telemetry.sensors });
    }
  }

  const finishSoilAction = useCallback(
    (commandId: string, appliedSequence: number | null) => {
      const action = submitted.current.get(commandId);
      if (!action) return;
      submitted.current.delete(commandId);
      if (appliedSequence !== null) {
        setConfirmed((current) => [
          ...current,
          { ...action, sequence: appliedSequence },
        ]);
      }
    },
    [],
  );

  useEffect(() => {
    if (!telemetry || !confirmed.length) return;
    const ready = confirmed.filter(
      ({ sequence }) => telemetry.sequence > sequence,
    );
    if (!ready.length) return;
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
    setConfirmed((current) =>
      current.filter(({ sequence }) => telemetry.sequence <= sequence),
    );
    if (Object.keys(changed).length) {
      setReadingHighlights((current) => ({ ...current, ...changed }));
    }
  }, [confirmed, telemetry]);

  useEffect(() => {
    if (!Object.keys(readingHighlights).length) return;
    const timer = setTimeout(() => setReadingHighlights({}), 1300);
    return () => clearTimeout(timer);
  }, [readingHighlights]);

  return { trackSoilAction, finishSoilAction, readingHighlights };
}
