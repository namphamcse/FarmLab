"use client";

import { useState, type FormEvent } from "react";
import { Icon, type IconName } from "@/components/icon";
import { type Farm, type Weather, weatherLabels } from "@/lib/demo-data";

export function ControlPanel({
  farm,
  onAction,
}: {
  farm: Farm;
  onAction: (
    title: string,
    detail: string,
    kind: "water" | "leaf" | "sun",
    weather?: Weather,
  ) => void;
}) {
  const [water, setWater] = useState("50");
  const [fertilizer, setFertilizer] = useState("5");
  const [ratio, setRatio] = useState("16–16–8");
  const enabled = farm.status === "running";
  function waterSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!enabled || !event.currentTarget.reportValidity()) return;
    onAction("Tưới nước", `${water} lít`, "water");
  }
  function fertilizerSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!enabled || !event.currentTarget.reportValidity()) return;
    onAction("Bón phân NPK", `${fertilizer} kg · Tỷ lệ ${ratio}`, "leaf");
  }
  return (
    <div className="control-stack">
      <div className="notice">
        <Icon name="info" size={18} />
        <span>
          Thao tác demo được ghi vào nhật ký. Các giá trị cảm biến mẫu không
          thay đổi.
        </span>
      </div>
      {!enabled && (
        <div className="notice warning">
          <Icon name="pause" size={18} />
          <span>Bắt đầu hoặc tiếp tục phiên để sử dụng các điều khiển.</span>
        </div>
      )}
      <div className="control-grid">
        <section className="panel control-card">
          <span className="sensor-icon blue">
            <Icon name="water" size={24} />
          </span>
          <h2>Tưới nước</h2>
          <p className="muted">Bổ sung nước cho lớp đất mô phỏng.</p>
          <form onSubmit={waterSubmit}>
            <label>
              Lượng nước (lít)
              <div className="unit-input">
                <input
                  type="number"
                  min="0.1"
                  max="100000"
                  step="0.1"
                  required
                  value={water}
                  onChange={(e) => setWater(e.target.value)}
                  disabled={!enabled}
                />
                <span>L</span>
              </div>
            </label>
            <div className="amount-presets">
              {[25, 50, 100].map((amount) => (
                <button
                  type="button"
                  key={amount}
                  className={Number(water) === amount ? "selected" : ""}
                  onClick={() => setWater(String(amount))}
                  disabled={!enabled}
                >
                  {amount} L
                </button>
              ))}
            </div>
            <button
              type="submit"
              className="button primary full"
              disabled={!enabled}
            >
              <Icon name="water" size={17} />
              Tưới nước
            </button>
          </form>
        </section>
        <section className="panel control-card">
          <span className="sensor-icon purple">
            <Icon name="leaf" size={24} />
          </span>
          <h2>Bón phân</h2>
          <p className="muted">Thiết lập lượng phân và thành phần NPK.</p>
          <form onSubmit={fertilizerSubmit}>
            <div className="form-grid">
              <label>
                Khối lượng (kg)
                <input
                  type="number"
                  min="0.1"
                  max="10000"
                  step="0.1"
                  required
                  value={fertilizer}
                  onChange={(e) => setFertilizer(e.target.value)}
                  disabled={!enabled}
                />
              </label>
              <label>
                Tỷ lệ N–P–K
                <select
                  value={ratio}
                  onChange={(e) => setRatio(e.target.value)}
                  disabled={!enabled}
                >
                  <option>16–16–8</option>
                  <option>20–20–15</option>
                  <option>15–15–15</option>
                </select>
              </label>
            </div>
            <p className="form-note">
              Quy đổi dinh dưỡng sẽ do mô hình đất xử lý.
            </p>
            <button
              type="submit"
              className="button primary full"
              disabled={!enabled}
            >
              <Icon name="leaf" size={17} />
              Bón phân
            </button>
          </form>
        </section>
      </div>
      <section className="panel weather-panel">
        <div className="panel-heading">
          <div>
            <h2>Kịch bản thời tiết</h2>
            <p className="muted">
              Khám phá nông trại trong những điều kiện khác nhau.
            </p>
          </div>
          <span className="tag">{weatherLabels[farm.weather]}</span>
        </div>
        <div className="weather-options">
          {(
            [
              {
                key: "sunny",
                icon: "sun",
                text: "Ngày nắng",
                detail: "Ánh sáng mạnh, ít mưa",
              },
              {
                key: "cloudy",
                icon: "cloud",
                text: "Nhiều mây",
                detail: "Mát mẻ, ánh sáng dịu",
              },
              {
                key: "rainy",
                icon: "water",
                text: "Mưa lớn",
                detail: "Tăng lượng nước trong đất",
              },
              {
                key: "storm",
                icon: "wind",
                text: "Giông bão",
                detail: "Mưa lớn và gió mạnh",
              },
            ] as {
              key: Weather;
              icon: IconName;
              text: string;
              detail: string;
            }[]
          ).map((option) => (
            <button
              key={option.key}
              disabled={!enabled}
              aria-pressed={farm.weather === option.key}
              className={`weather-option ${farm.weather === option.key ? "selected" : ""}`}
              onClick={() =>
                onAction("Đổi thời tiết", option.text, "sun", option.key)
              }
            >
              <Icon name={option.icon} size={28} />
              <strong>{option.text}</strong>
              <span>{option.detail}</span>
              {farm.weather === option.key && (
                <Icon name="check" size={16} className="weather-check" />
              )}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
