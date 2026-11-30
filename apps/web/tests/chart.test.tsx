import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { SensorChart } from "@/features/simulations/components/sensor-chart";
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
