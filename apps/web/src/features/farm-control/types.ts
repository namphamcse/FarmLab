import type { Weather } from "@/lib/demo-data";

export type ActionType = "IRRIGATE" | "FERTILIZE" | "CHANGE_WEATHER";
export type SoilActionType = Exclude<ActionType, "CHANGE_WEATHER">;

export type CommandStatus = "pending_publish" | "queued" | "applied" | "failed";

export type FailureSource = "publish" | "worker" | "worker_lost";

export interface IrrigatePayload {
  water_liters: number;
}

export interface FertilizePayload {
  fertilizer_kg: number;
  n_percent: number;
  p2o5_percent: number;
  k2o_percent: number;
}

export interface ChangeWeatherPayload {
  weather: Weather;
}

export type ActionPayload =
  | IrrigatePayload
  | FertilizePayload
  | ChangeWeatherPayload;

export type CreateActionRequest =
  | {
      command_id: string;
      type: "IRRIGATE";
      payload: IrrigatePayload;
    }
  | {
      command_id: string;
      type: "FERTILIZE";
      payload: FertilizePayload;
    }
  | {
      command_id: string;
      type: "CHANGE_WEATHER";
      payload: ChangeWeatherPayload;
    };

export interface ActionCommandRecord {
  command_id: string;
  simulation_id: string;
  type: ActionType;
  payload: Record<string, unknown>;
  status: CommandStatus;
  created_at: string;
  finished_at: string | null;
  failure_source: FailureSource | null;
  error_code: string | null;
  error_message: string | null;
}

export interface ActionCommandListResponse {
  items: ActionCommandRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
  request_id: string;
}

export const NPK_RATIO_PRESETS: Record<
  string,
  { n_percent: number; p2o5_percent: number; k2o_percent: number }
> = {
  "16–16–8": { n_percent: 16, p2o5_percent: 16, k2o_percent: 8 },
  "20–20–15": { n_percent: 20, p2o5_percent: 20, k2o_percent: 15 },
  "15–15–15": { n_percent: 15, p2o5_percent: 15, k2o_percent: 15 },
};

export const COMMAND_STATUS_LABELS: Record<CommandStatus, string> = {
  pending_publish: "Đang gửi",
  queued: "Đang chờ Worker",
  applied: "Đã áp dụng",
  failed: "Thất bại",
};

export function validateFertilizeInput(
  payload: FertilizePayload,
): string | null {
  const { fertilizer_kg, n_percent, p2o5_percent, k2o_percent } = payload;
  if (!Number.isFinite(fertilizer_kg) || fertilizer_kg <= 0) {
    return "Khối lượng phân bón phải lớn hơn 0 kg.";
  }
  for (const [label, value] of [
    ["N", n_percent],
    ["P₂O₅", p2o5_percent],
    ["K₂O", k2o_percent],
  ] as const) {
    if (!Number.isFinite(value) || value < 0 || value > 100) {
      return `Thành phần ${label} phải nằm trong khoảng 0–100%.`;
    }
  }
  const total = n_percent + p2o5_percent + k2o_percent;
  if (total <= 0) {
    return "Cần ít nhất một thành phần N, P₂O₅ hoặc K₂O lớn hơn 0%.";
  }
  if (total > 100) {
    return "Tổng tỷ lệ N + P₂O₅ + K₂O không được vượt quá 100%.";
  }
  return null;
}
