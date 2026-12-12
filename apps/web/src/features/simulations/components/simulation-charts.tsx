"use client";

import { useEffect, useRef, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Icon } from "@/components/icon";
import { getHistory } from "@/features/history/api";
import {
  formatVietnamDateTime,
  VIETNAM_TIME_LABEL,
  VIETNAM_TIME_ZONE,
} from "@/lib/vietnam-time";
import type { LatestTelemetry, SensorValues } from "../types";

const SAMPLE_LIMIT = 60;

const metrics: {
  label: string;
  unit: string;
  series: {
    key: keyof SensorValues;
    label: string;
    color: string;
    dash?: string;
  }[];
}[] = [
  {
    label: "Độ ẩm đất",
    unit: "%",
    series: [
      { key: "soil_moisture_percent", label: "Độ ẩm đất", color: "#23785e" },
    ],
  },
  {
    label: "Nhiệt độ",
    unit: "°C",
    series: [{ key: "temperature_c", label: "Nhiệt độ", color: "#a94e18" }],
  },
  {
    label: "Lượng mưa",
    unit: "mm/h",
    series: [{ key: "rainfall_mm_h", label: "Lượng mưa", color: "#266b9d" }],
  },
  {
    label: "NPK",
    unit: "mg/kg",
    series: [
      { key: "nitrogen_mg_kg", label: "Nitơ (N)", color: "#23785e" },
      {
        key: "phosphorus_mg_kg",
        label: "Phốt pho (P)",
        color: "#7555a6",
        dash: "6 3",
      },
      {
        key: "potassium_mg_kg",
        label: "Kali (K)",
        color: "#a94e18",
        dash: "2 3",
      },
    ],
  },
];

type Sample = Pick<LatestTelemetry, "sequence" | "simulated_time"> & {
  sensors: Partial<SensorValues>;
};

function mergeSamples(current: Sample[], incoming: Sample[]) {
  const samples = new Map<number, Sample>();
  for (const sample of [...incoming, ...current]) {
    if (
      Number.isFinite(sample.sequence) &&
      Number.isFinite(Date.parse(sample.simulated_time))
    ) {
      samples.set(sample.sequence, sample);
    }
  }
  return [...samples.values()]
    .sort((a, b) => a.sequence - b.sequence)
    .slice(-SAMPLE_LIMIT);
}

const tickTime = new Intl.DateTimeFormat("vi-VN", {
  timeZone: VIETNAM_TIME_ZONE,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

const readingNumber = new Intl.NumberFormat("vi-VN", {
  maximumFractionDigits: 2,
});

const integerNumber = new Intl.NumberFormat("vi-VN", {
  maximumFractionDigits: 0,
});

function formatAxisTick(value: number) {
  if (!Number.isFinite(value)) return "";
  return Math.abs(value) >= 1000
    ? integerNumber.format(value)
    : readingNumber.format(value);
}

function resolveYAxisDomain([min, max]: readonly [number, number]): [
  number,
  number,
] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  if (min === 0 && max === 0) return [0, 4];
  if (max - min < 0.5) {
    const low = Math.floor((min - 0.5) * 10) / 10;
    const high = Math.ceil((max + 0.5) * 10) / 10;
    return [min >= 0 ? Math.max(0, low) : low, high];
  }
  const pad = (max - min) * 0.08;
  const low = min >= 0 ? Math.max(0, min - pad) : min - pad;
  return [low, max + pad];
}

type ChartProps = {
  simulationId: string;
  latest?: LatestTelemetry | null;
  recent?: LatestTelemetry[];
  connected: boolean;
};

export function SimulationCharts(props: ChartProps) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="panel simulation-charts"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        <Icon name="chart" size={18} />
        Biểu đồ diễn biến
        <Icon name="down" size={16} />
      </summary>
      {open && <ChartContent key={props.simulationId} {...props} />}
    </details>
  );
}

function ChartContent({ simulationId, latest, recent, connected }: ChartProps) {
  const [samples, setSamples] = useState<Sample[]>(() =>
    mergeSamples([], [...(recent ?? []), ...(latest ? [latest] : [])]),
  );
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(true);
  const [historyFailed, setHistoryFailed] = useState(false);
  const [reloadCount, setReloadCount] = useState(0);
  const prevConnected = useRef(connected);
  const metric = metrics[selected];
  const data = samples.map((sample) => ({
    sequence: sample.sequence,
    timestamp: Date.parse(sample.simulated_time),
    ...sample.sensors,
  }));
  const timestampBySequence = new Map(
    data.map((point) => [point.sequence, point.timestamp]),
  );

  useEffect(() => {
    const incoming = [...(recent ?? []), ...(latest ? [latest] : [])];
    if (incoming.length > 0) {
      setSamples((current) => mergeSamples(current, incoming));
    }
  }, [latest, recent]);

  useEffect(() => {
    const wasConnected = prevConnected.current;
    prevConnected.current = connected;
    if (!wasConnected && connected) {
      setReloadCount((n) => n + 1);
    }
  }, [connected]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setHistoryFailed(false);
    void getHistory(simulationId, 0, "", "", controller.signal, {
      limit: SAMPLE_LIMIT,
      newestReadingsFirst: true,
    }).then(
      (history) => {
        if (controller.signal.aborted) return;
        setSamples((current) => mergeSamples(current, history.sensor_readings));
        setLoading(false);
      },
      () => {
        if (controller.signal.aborted) return;
        setHistoryFailed(true);
        setLoading(false);
      },
    );
    return () => controller.abort();
  }, [simulationId, reloadCount]);

  return (
    <div className="simulation-chart-content">
      <div
        className="chart-tabs"
        role="group"
        aria-label="Chọn thông số biểu đồ"
      >
        {metrics.map(({ label }, index) => (
          <button
            type="button"
            key={label}
            className={index === selected ? "active" : ""}
            aria-pressed={index === selected}
            onClick={() => setSelected(index)}
          >
            {label}
          </button>
        ))}
      </div>
      {historyFailed && (
        <div className="simulation-chart-feedback">
          <span role="status">Không tải được số đo trước đó.</span>
          <button
            type="button"
            className="button secondary small-button"
            onClick={() => setReloadCount((n) => n + 1)}
          >
            Thử lại
          </button>
        </div>
      )}
      {data.length >= 2 ? (
        <>
          <ul className="simulation-chart-legend" aria-label="Chú giải biểu đồ">
            {metric.series.map((series) => (
              <li key={series.key}>
                <i
                  style={{
                    color: series.color,
                    borderTopStyle: series.dash ? "dashed" : "solid",
                  }}
                />
                {series.label}
              </li>
            ))}
            <li>{metric.unit}</li>
          </ul>
          <div
            className="chart-container"
            aria-label={`Biểu đồ ${metric.label}`}
            role="group"
          >
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <LineChart
                data={data}
                margin={{ top: 8, right: 8, bottom: 4, left: 0 }}
                accessibilityLayer
              >
                <CartesianGrid
                  stroke="#e4ece6"
                  vertical={false}
                  strokeDasharray="4 4"
                />
                <XAxis
                  dataKey="sequence"
                  tickFormatter={(value: number | string) => {
                    const ts = timestampBySequence.get(Number(value));
                    return ts !== undefined ? tickTime.format(ts) : "";
                  }}
                  minTickGap={22}
                  tickLine={false}
                  tick={{ fontSize: 11, fill: "#4f665a" }}
                />
                <YAxis
                  width={54}
                  tickLine={false}
                  tick={{ fontSize: 11, fill: "#4f665a" }}
                  tickFormatter={formatAxisTick}
                  domain={resolveYAxisDomain}
                />
                <Tooltip
                  labelFormatter={(value) => {
                    const ts = timestampBySequence.get(Number(value));
                    return ts !== undefined
                      ? `${formatVietnamDateTime(ts)} (#${value})`
                      : `#${value}`;
                  }}
                  formatter={(value) => {
                    const numeric =
                      typeof value === "number" ? value : Number(value);
                    return Number.isFinite(numeric)
                      ? `${readingNumber.format(numeric)} ${metric.unit}`
                      : "—";
                  }}
                  contentStyle={{
                    border: "1px solid #d9e8df",
                    borderRadius: 10,
                  }}
                />
                {metric.series.map((series) => (
                  <Line
                    key={series.key}
                    dataKey={series.key}
                    name={series.label}
                    stroke={series.color}
                    strokeWidth={2.4}
                    strokeDasharray={series.dash}
                    dot={data.length < 4}
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p className="chart-caption">
            Giờ mô phỏng ({VIETNAM_TIME_LABEL}) · {data.length} số đo gần nhất
          </p>
        </>
      ) : (
        <p className="simulation-chart-empty" role="status">
          {loading ? "Đang tải số đo…" : "Cần ít nhất 2 số đo để vẽ biểu đồ."}
        </p>
      )}
    </div>
  );
}
