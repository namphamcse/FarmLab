import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  getSensorMoodAttributes,
  SensorTileBackdrop,
} from "@/features/simulations/components/simulation-readings-backdrop";

describe("SensorTileBackdrop", () => {
  it("computes reactive mood attributes for temperature, day/night light, rain and wind", () => {
    expect(getSensorMoodAttributes("temperature_c", 18)).toEqual({
      "data-thermal": "cool",
    });
    expect(getSensorMoodAttributes("temperature_c", 33)).toEqual({
      "data-thermal": "hot",
    });
    expect(getSensorMoodAttributes("light_lux", 0)).toEqual({
      "data-phase": "night",
    });
    expect(getSensorMoodAttributes("light_lux", 45000)).toEqual({
      "data-phase": "day",
    });
    expect(getSensorMoodAttributes("rainfall_mm_h", 14)).toEqual({
      "data-rain": "heavy",
    });
    expect(getSensorMoodAttributes("wind_speed_m_s", 9)).toEqual({
      "data-wind": "strong",
    });
  });

  it("renders decorative aria-hidden backdrops for environment and nutrient cards", () => {
    const { container, rerender } = render(
      <SensorTileBackdrop sensor="light_lux" value={0} percent={0} />,
    );
    expect(container.firstElementChild?.getAttribute("aria-hidden")).toBe("true");
    expect(container.querySelector("svg")).not.toBeNull();

    rerender(
      <SensorTileBackdrop
        sensor="soil_moisture_percent"
        value={45}
        percent={45}
      />,
    );
    expect(container.querySelector("path")).not.toBeNull();
  });
});
