import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SensorChart } from "@/features/simulations/components/sensor-chart";
import { SimulationCharts } from "@/features/simulations/components/simulation-charts";
import type { LatestTelemetry } from "@/features/simulations/types";
import { chartData } from "@/lib/demo-data";

it("switches chart metric and interval while preserving a readable summary", () => {
  render(<SensorChart />);
  expect(screen.getByRole("img").getAttribute("aria-label")).toContain(
    "Độ ẩm đất",
  );
  fireEvent.click(screen.getByRole("button", { name: "Nhiệt độ" }));
  expect(screen.getByRole("img").getAttribute("aria-label")).toContain("°C");
  fireEvent.change(
    screen.getByRole("combobox", { name: "Khoảng thời gian biểu đồ" }),
    { target: { value: "12" } },
  );
  expect(screen.getByRole("img").getAttribute("aria-label")).toContain(
    "từ 32 đến 24 °C",
  );
});

it("provides the endpoint needed for complete 12-hour and 24-hour chart windows", () => {
  const hours = chartData.map((point) => Number(point.time.split(":")[0]));
  expect(hours.at(-1)! - hours[0]).toBe(24);
  expect(hours.at(-1)! - hours[6]).toBe(12);
});

it("merges recent history with live readings, preserving action samples at the same simulated time", async () => {
  const sample: LatestTelemetry = {
    event_id: "sample-2",
    sequence: 2,
    simulated_time: "2026-12-12T05:00:00Z",
    sensors: {
      soil_moisture_percent: 30,
      temperature_c: 25,
      rainfall_mm_h: 0,
      nitrogen_mg_kg: 120,
      phosphorus_mg_kg: 45,
      potassium_mg_kg: 180,
      air_humidity_percent: 60,
      light_lux: 70000,
      wind_speed_m_s: 2,
    },
  };
  const fetcher = vi.fn(async (_url: string) =>
    Response.json({ sensor_readings: [sample, { ...sample, sequence: 1 }] }),
  );
  vi.stubGlobal("fetch", fetcher);
  try {
    const props = { simulationId: "run", connected: true };
    const view = render(<SimulationCharts {...props} latest={sample} />);
    const details = screen.getByText("Biểu đồ diễn biến").closest("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    await screen.findByText(/2 số đo gần nhất/);
    expect(
      new URL(fetcher.mock.calls[0][0]).searchParams.get(
        "newest_readings_first",
      ),
    ).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "NPK" }));
    const legend = within(
      screen.getByRole("list", { name: "Chú giải biểu đồ" }),
    );
    expect(legend.getByText("Phốt pho (P)")).toBeDefined();
    expect(legend.getByText("mg/kg")).toBeDefined();
    view.rerender(
      <SimulationCharts {...props} latest={{ ...sample, sequence: 3 }} />,
    );
    await screen.findByText(/3 số đo gần nhất/);
  } finally {
    vi.unstubAllGlobals();
  }
});

it("does not refetch history on disconnect, refetches on reconnect, and isolates samples across simulation switches", async () => {
  const baseSensors: LatestTelemetry["sensors"] = {
    soil_moisture_percent: 35,
    temperature_c: 26,
    rainfall_mm_h: 0,
    nitrogen_mg_kg: 120,
    phosphorus_mg_kg: 45,
    potassium_mg_kg: 180,
    air_humidity_percent: 62,
    light_lux: 50000,
    wind_speed_m_s: 2,
  };
  const run1Samples: LatestTelemetry[] = [
    {
      event_id: "r1-1",
      sequence: 1,
      simulated_time: "2026-12-12T05:00:00Z",
      sensors: baseSensors,
    },
    {
      event_id: "r1-2",
      sequence: 2,
      simulated_time: "2026-12-12T05:00:00Z",
      sensors: { ...baseSensors, soil_moisture_percent: 42 },
    },
  ];
  const run2Samples: LatestTelemetry[] = [
    {
      event_id: "r2-1",
      sequence: 1,
      simulated_time: "2026-12-12T06:00:00Z",
      sensors: { ...baseSensors, soil_moisture_percent: 50 },
    },
  ];

  const fetcher = vi.fn(async (url: string) => {
    if (url.includes("/run-2/")) {
      return Response.json({ sensor_readings: run2Samples });
    }
    return Response.json({ sensor_readings: run1Samples });
  });
  vi.stubGlobal("fetch", fetcher);
  try {
    const view = render(
      <SimulationCharts
        simulationId="run-1"
        connected={true}
        recent={run1Samples}
        latest={run1Samples[1]}
      />,
    );
    const details = screen.getByText("Biểu đồ diễn biến").closest("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    await screen.findByText(/2 số đo gần nhất/);
    expect(fetcher).toHaveBeenCalledTimes(1);

    // Disconnecting must not trigger a failing history request.
    view.rerender(
      <SimulationCharts
        simulationId="run-1"
        connected={false}
        recent={run1Samples}
        latest={run1Samples[1]}
      />,
    );
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/Không tải được số đo trước đó/)).toBeNull();

    // Reconnecting backfills history once.
    view.rerender(
      <SimulationCharts
        simulationId="run-1"
        connected={true}
        recent={run1Samples}
        latest={run1Samples[1]}
      />,
    );
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));

    // Switching simulationId resets previous run's samples even without an outer key.
    view.rerender(
      <SimulationCharts
        simulationId="run-2"
        connected={true}
        recent={run2Samples}
        latest={run2Samples[0]}
      />,
    );
    await screen.findByText(/Cần ít nhất 2 số đo để vẽ biểu đồ/);
  } finally {
    vi.unstubAllGlobals();
  }
});
