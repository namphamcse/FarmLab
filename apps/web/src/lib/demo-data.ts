export type RunStatus = "running" | "paused" | "ready" | "stopped";
export type Weather = "sunny" | "cloudy" | "rainy" | "storm";
export type Soil = "loam" | "sandy" | "clay";
export type View = "overview" | "farms" | "controls" | "history" | "workers";

export interface Farm {
  id: string;
  name: string;
  location: string;
  area: number;
  soil: Soil;
  moisture: number;
  weather: Weather;
  speed: number;
  seed: number;
  status: RunStatus;
  worker: string | null;
  hasPendingCommand?: boolean;
}

export function isFarmEditLocked(farm: Farm) {
  return farm.hasPendingCommand || farm.status === "running" || farm.status === "paused";
}

export interface Activity {
  id: string;
  farmId: string;
  title: string;
  detail: string;
  time: string;
  kind: "water" | "leaf" | "sun" | "play" | "clock";
}

export const statusLabels: Record<RunStatus, string> = {
  running: "Đang chạy",
  paused: "Tạm dừng",
  ready: "Sẵn sàng",
  stopped: "Đã dừng",
};
export const weatherLabels: Record<Weather, string> = {
  sunny: "Nắng",
  cloudy: "Nhiều mây",
  rainy: "Mưa",
  storm: "Giông bão",
};
export const soilLabels: Record<Soil, string> = {
  loam: "Đất thịt",
  sandy: "Đất cát",
  clay: "Đất sét",
};

export const initialFarms: Farm[] = [
  {
    id: "farm-01",
    name: "Vườn ban mai",
    location: "Khu A · Rau màu",
    area: 100,
    soil: "loam",
    moisture: 42.8,
    weather: "sunny",
    speed: 60,
    seed: 42,
    status: "running",
    worker: "worker_01",
  },
  {
    id: "farm-02",
    name: "Cánh đồng xanh",
    location: "Khu B · Cây trồng",
    area: 200,
    soil: "sandy",
    moisture: 35.2,
    weather: "cloudy",
    speed: 60,
    seed: 24,
    status: "running",
    worker: "worker_02",
  },
  {
    id: "farm-03",
    name: "Vườn thực nghiệm",
    location: "Khu C · Thử nghiệm",
    area: 150,
    soil: "clay",
    moisture: 30,
    weather: "rainy",
    speed: 1,
    seed: 12,
    status: "ready",
    worker: null,
  },
];

export const initialActivities: Activity[] = [
  {
    id: "a1",
    farmId: "farm-01",
    title: "Tưới nước",
    detail: "50 lít · Thao tác mẫu",
    time: "10:42",
    kind: "water",
  },
  {
    id: "a2",
    farmId: "farm-01",
    title: "Bón phân NPK",
    detail: "5 kg · Tỷ lệ 16–16–8",
    time: "10:30",
    kind: "leaf",
  },
  {
    id: "a3",
    farmId: "farm-02",
    title: "Đổi thời tiết",
    detail: "Nhiều mây · Kịch bản mẫu",
    time: "10:15",
    kind: "sun",
  },
  {
    id: "a4",
    farmId: "farm-01",
    title: "Bắt đầu phiên mô phỏng",
    detail: "Tốc độ 60× · worker_01",
    time: "09:00",
    kind: "play",
  },
];

// Fixed presentation data, never used as a simulation model.
export const chartData = [
  { time: "00:00", moisture: 35, temperature: 24, nitrogen: 110 },
  { time: "02:00", moisture: 34, temperature: 23, nitrogen: 109 },
  { time: "04:00", moisture: 33, temperature: 22, nitrogen: 108 },
  { time: "06:00", moisture: 38, temperature: 24, nitrogen: 112 },
  { time: "08:00", moisture: 46, temperature: 27, nitrogen: 126 },
  { time: "10:00", moisture: 43, temperature: 29, nitrogen: 124 },
  { time: "12:00", moisture: 41, temperature: 32, nitrogen: 122 },
  { time: "14:00", moisture: 40, temperature: 33, nitrogen: 121 },
  { time: "16:00", moisture: 45, temperature: 30, nitrogen: 125 },
  { time: "18:00", moisture: 44, temperature: 28, nitrogen: 123 },
  { time: "20:00", moisture: 43, temperature: 26, nitrogen: 121 },
  { time: "22:00", moisture: 42.8, temperature: 25, nitrogen: 120 },
  { time: "24:00", moisture: 42.8, temperature: 24, nitrogen: 120 },
];

export const runHistory = [
  {
    id: "SIM-024",
    farm: "Vườn ban mai",
    scenario: "Ngày nắng",
    duration: "24 giờ",
    water: "150 L",
    status: "Hoàn tất",
    date: "24/11/2026",
  },
  {
    id: "SIM-023",
    farm: "Cánh đồng xanh",
    scenario: "Mưa lớn",
    duration: "12 giờ",
    water: "0 L",
    status: "Hoàn tất",
    date: "24/11/2026",
  },
  {
    id: "SIM-022",
    farm: "Vườn thực nghiệm",
    scenario: "Khô hạn",
    duration: "48 giờ",
    water: "320 L",
    status: "Đã dừng",
    date: "23/11/2026",
  },
  {
    id: "SIM-021",
    farm: "Vườn ban mai",
    scenario: "Ngày nắng",
    duration: "24 giờ",
    water: "120 L",
    status: "Hoàn tất",
    date: "23/11/2026",
  },
  {
    id: "SIM-020",
    farm: "Cánh đồng xanh",
    scenario: "Giông bão",
    duration: "6 giờ",
    water: "0 L",
    status: "Hoàn tất",
    date: "22/11/2026",
  },
];
