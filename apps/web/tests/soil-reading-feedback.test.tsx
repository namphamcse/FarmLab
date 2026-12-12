import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useSoilReadingFeedback } from "@/features/simulations/hooks/use-soil-reading-feedback";
import type { LatestTelemetry } from "@/features/simulations/types";

const initial: LatestTelemetry = {
  event_id: "initial",
  sequence: 10,
  simulated_time: "2026-12-12T00:00:00Z",
  sensors: {
    temperature_c: 24,
    air_humidity_percent: 65,
    light_lux: 4000,
    rainfall_mm_h: 0,
    wind_speed_m_s: 2,
    soil_moisture_percent: 30,
    nitrogen_mg_kg: 40,
    phosphorus_mg_kg: 20,
    potassium_mg_kg: 50,
  },
};

it("highlights only changed readouts from a sample after a successful local soil action", () => {
  const { result, rerender } = renderHook(
    ({ telemetry }) => useSoilReadingFeedback("simulation", telemetry),
    { initialProps: { telemetry: initial } },
  );
  act(() => {
    result.current.trackSoilAction("water", "IRRIGATE");
    result.current.trackSoilAction("fertilizer", "FERTILIZE");
    result.current.finishSoilAction("water", null);
  });

  const beforeConfirmation = {
    ...initial,
    event_id: "before-confirmation",
    sequence: 11,
    sensors: { ...initial.sensors, nitrogen_mg_kg: 39.5 },
  };
  rerender({ telemetry: beforeConfirmation });
  act(() => result.current.finishSoilAction("fertilizer", 12));
  expect(result.current.readingHighlights).toEqual({});

  const afterConfirmation = {
    ...initial,
    event_id: "after-confirmation",
    sequence: 13,
    sensors: {
      ...initial.sensors,
      soil_moisture_percent: 29,
      nitrogen_mg_kg: 45,
      phosphorus_mg_kg: 20.02,
      potassium_mg_kg: 57,
    },
  };
  rerender({ telemetry: afterConfirmation });
  expect(result.current.readingHighlights).toEqual({
    nitrogen_mg_kg: "after-confirmation",
    potassium_mg_kg: "after-confirmation",
  });
  rerender({
    telemetry: { ...afterConfirmation, event_id: "later", sequence: 14 },
  });
  expect(result.current.readingHighlights.nitrogen_mg_kg).toBe(
    "after-confirmation",
  );
});

it("clears tracked soil actions when cancelled or expired before confirmation", () => {
  vi.useFakeTimers();
  try {
    const { result, rerender } = renderHook(
      ({ telemetry }) => useSoilReadingFeedback("simulation", telemetry, 5000),
      { initialProps: { telemetry: initial } },
    );

    act(() => {
      result.current.trackSoilAction("cancelled-cmd", "IRRIGATE");
      result.current.cancelSoilAction("cancelled-cmd");
      result.current.finishSoilAction("cancelled-cmd", 11);
    });
    rerender({
      telemetry: {
        ...initial,
        event_id: "after-cancel",
        sequence: 12,
        sensors: { ...initial.sensors, soil_moisture_percent: 38 },
      },
    });
    expect(result.current.readingHighlights).toEqual({});

    act(() => {
      result.current.trackSoilAction("expired-cmd", "FERTILIZE");
    });
    act(() => {
      vi.advanceTimersByTime(5001);
    });
    act(() => {
      result.current.finishSoilAction("expired-cmd", 13);
    });
    rerender({
      telemetry: {
        ...initial,
        event_id: "after-expiry",
        sequence: 14,
        sensors: { ...initial.sensors, nitrogen_mg_kg: 90 },
      },
    });
    expect(result.current.readingHighlights).toEqual({});
  } finally {
    vi.useRealTimers();
  }
});
