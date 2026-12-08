// Contract-aligned TypeScript types for F3 Simulation Lifecycle, Workers & Realtime.

export type ApiRunStatus = "READY" | "RUNNING" | "PAUSED" | "STOPPED";
export type StopReason = "user_stop" | "worker_lost";
export type CommandStatus = "pending_publish" | "queued" | "applied" | "failed";
export type WorkerOnlineStatus = "ONLINE" | "OFFLINE";
export type WeatherPreset = "sunny" | "cloudy" | "rainy" | "storm";
export type SoilType = "sandy" | "loam" | "clay";

export interface SensorValues {
  temperature_c: number;
  air_humidity_percent: number;
  light_lux: number;
  rainfall_mm_h: number;
  wind_speed_m_s: number;
  soil_moisture_percent: number;
  nitrogen_mg_kg: number;
  phosphorus_mg_kg: number;
  potassium_mg_kg: number;
}

export interface LatestTelemetry {
  event_id: string;
  sequence: number;
  simulated_time: string;
  sensors: SensorValues;
}

export interface FarmConfigSnapshot {
  name: string;
  area_m2: number;
  weather: WeatherPreset;
  soil: {
    type: SoilType;
    initial_moisture_percent: number;
  };
  simulation: {
    speed_multiplier: 1 | 60 | 360;
    random_seed: number;
  };
}

export interface SimulationDetail {
  simulation_id: string;
  farm_id: string;
  worker_id: string | null;
  status: ApiRunStatus;
  farm_config: FarmConfigSnapshot;
  initial_simulated_time: string;
  pending_command_id: string | null;
  last_lifecycle_sequence: number | null;
  created_at: string;
  started_at: string | null;
  stopped_at: string | null;
  stop_reason: StopReason | null;
  latest_telemetry: LatestTelemetry | null;
}

export interface SimulationCommandAccepted {
  simulation_id: string;
  command_id: string;
  farm_id: string;
  worker_id: string | null;
  status: ApiRunStatus;
  pending_command_id: string | null;
  command_status: CommandStatus | null;
  stop_reason: StopReason | null;
}

export interface FarmRunSummary {
  simulation_id: string;
  status: ApiRunStatus;
  created_at: string;
}

export interface SimulationListResult {
  items: FarmRunSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface WorkerAssignedRun {
  simulation_id: string;
  farm_id: string;
  farm_name: string;
  status: ApiRunStatus;
  pending_command_id: string | null;
  created_at: string;
  started_at: string | null;
}

export interface WorkerNodeInfo {
  worker_id: string;
  online: boolean;
  status: WorkerOnlineStatus;
  last_seen_at: string | null;
  last_heartbeat_at: string | null;
  run_count: number;
  runs: WorkerAssignedRun[];
}

export interface WorkerListResult {
  items: WorkerNodeInfo[];
  total: number;
  limit: number;
  offset: number;
}

export type RealtimeKind = "telemetry" | "event" | "heartbeat" | "run_update";

export interface RealtimeEnvelope {
  event_id: string;
  kind: RealtimeKind;
  simulation_id: string | null;
  routing_key: string;
  data: Record<string, unknown>;
}
