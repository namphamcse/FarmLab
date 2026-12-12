"use client";

import { useId, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { chartData } from "@/lib/demo-data";

const metrics = {
  moisture: { label: "Độ ẩm đất", unit: "%", color: "#28785b" },
  temperature: { label: "Nhiệt độ", unit: "°C", color: "#c68537" },
  nitrogen: { label: "Nitrogen", unit: "mg/kg", color: "#7966b3" },
};

export function SensorChart() {
  const gradientId = useId();
  const [metric, setMetric] = useState<keyof typeof metrics>("moisture");
  const [range, setRange] = useState("24");
  const current = metrics[metric];
  const data = range === "12" ? chartData.slice(6) : chartData;
  return (
    <section className="panel chart-panel">
      <div className="panel-heading">
        <div>
          <h2>Diễn biến cảm biến</h2>
          <p className="muted">Quan sát sự thay đổi của môi trường</p>
        </div>
        <select
          className="compact-select"
          aria-label="Khoảng thời gian biểu đồ"
          value={range}
          onChange={(e) => setRange(e.target.value)}
        >
          <option value="24">24 giờ mẫu</option>
          <option value="12">12 giờ mẫu</option>
        </select>
      </div>
      <div className="chart-tabs" role="group" aria-label="Chọn cảm biến">
        {Object.entries(metrics).map(([key, value]) => (
          <button
            key={key}
            className={metric === key ? "active" : ""}
            aria-pressed={metric === key}
            onClick={() => setMetric(key as keyof typeof metrics)}
          >
            {value.label}
          </button>
        ))}
      </div>
      <div className="chart-meta">
        <span>{current.unit}</span>
        <span>
          <i style={{ background: current.color }} />
          {current.label}
        </span>
      </div>
      <div
        className="chart-container"
        role="img"
        aria-label={`Biểu đồ ${current.label} minh họa, từ ${data[0][metric]} đến ${data[data.length - 1][metric]} ${current.unit}. Không phải dữ liệu trực tiếp.`}
      >
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <AreaChart
            data={data}
            margin={{ top: 12, right: 12, bottom: 0, left: -25 }}
            accessibilityLayer
          >
            <defs>
              <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={current.color} stopOpacity={0.2} />
                <stop
                  offset="95%"
                  stopColor={current.color}
                  stopOpacity={0.01}
                />
              </linearGradient>
            </defs>
            <CartesianGrid
              strokeDasharray="4 5"
              vertical={false}
              stroke="#e7ece8"
            />
            <XAxis
              dataKey="time"
              tickLine={false}
              axisLine={false}
              tick={{ fontSize: 12, fill: "#7b8982" }}
              minTickGap={22}
              dy={10}
            />
            <YAxis
              tickLine={false}
              axisLine={false}
              tick={{ fontSize: 12, fill: "#7b8982" }}
              domain={["auto", "auto"]}
            />
            <Tooltip
              contentStyle={{
                border: "1px solid #e4ebe6",
                borderRadius: 12,
                fontSize: 14,
              }}
              formatter={(value) => [`${value} ${current.unit}`, current.label]}
            />
            <Area
              type="monotone"
              dataKey={metric}
              stroke={current.color}
              strokeWidth={2.5}
              fill={`url(#${gradientId})`}
              activeDot={{ r: 5, strokeWidth: 3, stroke: "white" }}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <p className="chart-caption">
        Bộ dữ liệu minh họa cố định · Chưa kết nối telemetry
      </p>
    </section>
  );
}
