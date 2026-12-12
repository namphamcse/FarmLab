export const VIETNAM_TIME_ZONE = "Asia/Ho_Chi_Minh";
export const VIETNAM_TIME_LABEL = "UTC+7";

const dateTimeFormatter = new Intl.DateTimeFormat("vi-VN", {
  timeZone: VIETNAM_TIME_ZONE,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

export function formatVietnamDateTime(value: string | number | null | undefined) {
  const timestamp = typeof value === "number" ? value : Date.parse(value ?? "");
  return Number.isFinite(timestamp) ? dateTimeFormatter.format(timestamp) : "—";
}

export function vietnamDateTimeLocalToUtc(value: string) {
  return new Date(`${value}+07:00`).toISOString();
}
