"use client";

import { useRef, useState, type FormEvent } from "react";
import { Modal } from "@/components/modal";
import { newCommandId } from "@/features/simulations/api";
import {
  type Farm,
  type Soil,
  type Weather,
  soilLabels,
  weatherLabels,
} from "@/lib/demo-data";

export function FarmForm({
  farm,
  onClose,
  onSave,
  demo = true,
}: {
  farm?: Farm;
  onClose: () => void;
  onSave: (farm: Farm) => void | Promise<void>;
  demo?: boolean;
}) {
  const [error, setError] = useState("");
  const saving = useRef(false);
  const [pending, setPending] = useState(false);
  const preserveLargeSeed = !demo && !!farm && !Number.isSafeInteger(farm.seed);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving.current) return;
    const data = new FormData(event.currentTarget);
    const name = String(data.get("name")).trim();
    if (!name) {
      setError("Vui lòng nhập tên nông trại.");
      return;
    }
    const area = Number(data.get("area"));
    if (!Number.isFinite(area) || area <= 0) {
      setError("Diện tích phải lớn hơn 0.");
      return;
    }
    const rawSeed = String(data.get("seed"));
    const keepSeed = preserveLargeSeed && rawSeed === "";
    const seed = keepSeed ? farm.seed : Number(rawSeed);
    if (!keepSeed && (!Number.isSafeInteger(seed) || seed < 0)) {
      setError("Random seed phải là số nguyên không âm hợp lệ.");
      return;
    }
    saving.current = true;
    setPending(true);
    setError("");
    try {
      await onSave({
        id: farm?.id ?? (demo ? `farm-${newCommandId()}` : ""),
        name,
        location: String(data.get("location")).trim() || "Nông trại mới",
        area,
        soil: data.get("soil") as Soil,
        moisture: Number(data.get("moisture")),
        weather: data.get("weather") as Weather,
        speed: Number(data.get("speed")),
        seed,
        status: farm?.status ?? "ready",
        worker: farm?.worker ?? null,
      });
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "Không lưu được nông trại.",
      );
    } finally {
      saving.current = false;
      setPending(false);
    }
  }
  return (
    <Modal
      title={farm ? "Chỉnh sửa nông trại" : "Tạo nông trại mới"}
      onClose={() => {
        if (!saving.current) onClose();
      }}
    >
      <p className="muted modal-intro">
        Thiết lập môi trường ban đầu cho phiên mô phỏng của bạn.
      </p>
      <form onSubmit={submit} className="farm-form">
        <label>
          Tên nông trại
          <input
            name="name"
            placeholder="Ví dụ: Vườn ban mai"
            defaultValue={farm?.name}
            maxLength={demo ? 60 : undefined}
            required
            autoFocus
          />
        </label>
        {demo && (
          <label>
            Mô tả khu vực
            <input
              name="location"
              placeholder="Ví dụ: Khu A · Rau màu"
              defaultValue={farm?.location}
              maxLength={80}
            />
          </label>
        )}
        <div className="form-grid">
          <label>
            Diện tích (m²)
            <input
              name="area"
              type="number"
              min={demo ? 1 : 0}
              max={demo ? 1000000 : undefined}
              step={demo ? "0.1" : "any"}
              defaultValue={farm?.area ?? 100}
              required
            />
          </label>
          <label>
            Loại đất
            <select name="soil" defaultValue={farm?.soil ?? "loam"}>
              {Object.entries(soilLabels).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="form-grid">
          <label>
            Độ ẩm ban đầu (%)
            <input
              name="moisture"
              type="number"
              min="0"
              max="100"
              step={demo ? "0.1" : "any"}
              defaultValue={farm?.moisture ?? 30}
              required
            />
          </label>
          <label>
            Thời tiết
            <select name="weather" defaultValue={farm?.weather ?? "sunny"}>
              {Object.entries(weatherLabels).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="form-grid">
          <label>
            Tốc độ mô phỏng
            <select name="speed" defaultValue={farm?.speed ?? 60}>
              <option value="1">1× — Thời gian thực</option>
              <option value="60">60× — 1 giây = 1 phút</option>
              <option value="360">360× — 1 giây = 6 phút</option>
            </select>
          </label>
          <label>
            Random seed
            <input
              name="seed"
              type="number"
              min="0"
              max={demo ? 2147483647 : Number.MAX_SAFE_INTEGER}
              step="1"
              defaultValue={preserveLargeSeed ? "" : (farm?.seed ?? 42)}
              placeholder={
                preserveLargeSeed ? "Để trống để giữ seed hiện tại" : undefined
              }
              required={!preserveLargeSeed}
            />
          </label>
        </div>
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        {demo && (
          <p className="form-note">
            Bản demo: thay đổi chỉ được giữ trong phiên trình duyệt hiện tại.
          </p>
        )}
        <div className="modal-actions">
          <button
            type="button"
            className="button secondary"
            onClick={onClose}
            disabled={pending}
          >
            Hủy
          </button>
          <button className="button primary" type="submit" disabled={pending}>
            {pending ? "Đang lưu…" : farm ? "Lưu thay đổi" : "Tạo nông trại"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
