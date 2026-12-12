import type { CSSProperties } from "react";
import type { SensorValues } from "../types";
import styles from "./simulation-readings.module.css";

const cardRainDrops = [
  { left: "14%", top: "10%", animationDelay: "-120ms" },
  { left: "34%", top: "38%", animationDelay: "-390ms" },
  { left: "52%", top: "18%", animationDelay: "-60ms" },
  { left: "70%", top: "48%", animationDelay: "-510ms" },
  { left: "86%", top: "24%", animationDelay: "-260ms" },
  { left: "24%", top: "62%", animationDelay: "-440ms" },
  { left: "62%", top: "66%", animationDelay: "-190ms" },
];

export function getSensorMoodAttributes(
  key: keyof SensorValues,
  value: number | undefined,
): Record<string, string | undefined> {
  if (key === "temperature_c" && value !== undefined) {
    return {
      "data-thermal": value < 20 ? "cool" : value <= 30 ? "mild" : "hot",
    };
  }
  if (key === "light_lux" && value !== undefined) {
    return {
      "data-phase": value <= 10 ? "night" : "day",
    };
  }
  if (key === "rainfall_mm_h" && value !== undefined) {
    return {
      "data-rain": value >= 10 ? "heavy" : value > 0.1 ? "light" : "none",
    };
  }
  if (key === "wind_speed_m_s" && value !== undefined) {
    return {
      "data-wind": value >= 8 ? "strong" : value >= 4 ? "breezy" : "calm",
    };
  }
  return {};
}

export function SensorTileBackdrop({
  sensor,
  value,
  percent,
}: {
  sensor: keyof SensorValues;
  value: number | undefined;
  percent: number;
}) {
  if (sensor === "soil_moisture_percent") {
    return (
      <div className={styles.backdrop} aria-hidden="true">
        <div className={styles.waterFill}>
          <svg
            className={styles.waterWave}
            viewBox="0 0 120 12"
            preserveAspectRatio="none"
          >
            <path
              d="M0 6 Q10 1 20 6 T40 6 T60 6 T80 6 T100 6 T120 6 V12 H0 Z"
              fill="currentColor"
            />
          </svg>
        </div>
      </div>
    );
  }

  if (sensor === "temperature_c") {
    const mercuryHeight = Math.max(4, (percent / 100) * 26);
    const mercuryY = 32 - mercuryHeight;
    const fill =
      value !== undefined && value > 30
        ? "#e07246"
        : value !== undefined && value < 20
          ? "#4ea3cc"
          : "#e09c48";
    return (
      <div className={styles.backdrop} aria-hidden="true">
        <div className={styles.thermalGlow} />
        <svg className={styles.thermoSvg} viewBox="0 0 18 46" fill="none">
          <rect
            x="6.5"
            y="4"
            width="5"
            height="30"
            rx="2.5"
            fill="#eef3f0"
            stroke="#c5d6cc"
            strokeWidth="1"
          />
          <rect
            className={styles.thermoMercury}
            x="7.5"
            y={mercuryY.toFixed(1)}
            width="3"
            height={mercuryHeight.toFixed(1)}
            rx="1.5"
            fill={fill}
          />
          <circle cx="9" cy="36" r="5" fill={fill} />
        </svg>
      </div>
    );
  }

  if (sensor === "air_humidity_percent") {
    const mistAlpha = Math.max(0.22, Math.min(0.85, (percent / 100) * 0.85));
    return (
      <div
        className={styles.backdrop}
        style={{ "--mist-alpha": mistAlpha.toFixed(2) } as CSSProperties}
        aria-hidden="true"
      >
        <div className={styles.mistLayer}>
          <span className={styles.mistPuff} />
          <span className={styles.mistPuff} />
        </div>
      </div>
    );
  }

  if (sensor === "light_lux") {
    const isNight = value !== undefined && value <= 10;
    const sunAlpha = Math.max(0.28, Math.min(0.95, 0.25 + (percent / 100) * 0.7));
    return (
      <div
        className={styles.backdrop}
        style={{ "--sun-alpha": sunAlpha.toFixed(2) } as CSSProperties}
        aria-hidden="true"
      >
        {isNight ? (
          <div className={styles.nightSky}>
            <svg className={styles.moonIcon} viewBox="0 0 24 24" fill="currentColor">
              <path d="M18.5 14.5A7 7 0 0 1 9.5 5.5a7.5 7.5 0 1 0 9 9Z" />
            </svg>
            <span className={styles.star} />
            <span className={styles.star} />
            <span className={styles.star} />
          </div>
        ) : (
          <>
            <div className={styles.sunOrb} />
            <svg
              className={styles.sunRays}
              viewBox="0 0 36 36"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
            >
              <circle cx="18" cy="18" r="5.5" fill="currentColor" stroke="none" />
              <path d="M18 4v4M18 28v4M4 18h4M28 18h4M8.1 8.1l2.8 2.8M25.1 25.1l2.8 2.8M27.9 8.1l-2.8 2.8M10.9 25.1l-2.8 2.8" />
            </svg>
          </>
        )}
      </div>
    );
  }

  if (sensor === "rainfall_mm_h") {
    return (
      <div className={styles.backdrop} aria-hidden="true">
        <div className={styles.rainWash} />
        <div className={styles.rainField}>
          {cardRainDrops.map((drop) => (
            <span
              className={styles.rainDrop}
              key={`${drop.left}-${drop.top}`}
              style={drop}
            />
          ))}
        </div>
      </div>
    );
  }

  if (sensor === "wind_speed_m_s") {
    return (
      <div className={styles.backdrop} aria-hidden="true">
        <svg
          className={styles.windSvg}
          viewBox="0 0 80 44"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
        >
          <path
            className={styles.windLine}
            d="M6 12 H54 C60 12 63 8 60 5 C57 2 52 5 53 9"
          />
          <path
            className={styles.windLine}
            d="M14 23 H68 C74 23 76 28 72 31 C69 33 65 30 66 27"
          />
          <path className={styles.windLine} d="M4 34 H46" />
        </svg>
      </div>
    );
  }

  // Nutrients: nitrogen_mg_kg, phosphorus_mg_kg, potassium_mg_kg
  return (
    <div className={styles.backdrop} aria-hidden="true">
      <div className={styles.nutrientFill} />
      <div className={styles.nutrientSpecks} />
    </div>
  );
}
