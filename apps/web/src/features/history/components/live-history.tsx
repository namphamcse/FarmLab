"use client";

import { useEffect, useState, type FormEvent } from "react";
import type { Farm } from "@/lib/demo-data";
import { formatVietnamDateTime, VIETNAM_TIME_LABEL } from "@/lib/vietnam-time";
import { getHistory, getRuns, type History, type RunPage } from "../api";

const columns = [
  ["temperature_c", "Nhiệt độ (°C)"],
  ["air_humidity_percent", "Ẩm không khí (%)"],
  ["light_lux", "Ánh sáng (lux)"],
  ["rainfall_mm_h", "Mưa (mm/h)"],
  ["wind_speed_m_s", "Gió (m/s)"],
  ["soil_moisture_percent", "Ẩm đất (%)"],
  ["nitrogen_mg_kg", "N (mg/kg)"],
  ["phosphorus_mg_kg", "P (mg/kg)"],
  ["potassium_mg_kg", "K (mg/kg)"],
] as const;
export function LiveHistory({
  farms,
  selectedId,
}: {
  farms: Farm[];
  selectedId: string;
}) {
  const [farmId, setFarmId] = useState(selectedId || farms[0]?.id || "");
  const [runId, setRunId] = useState("");
  const [runOffset, setRunOffset] = useState(0);
  const [runs, setRuns] = useState<RunPage | null>(null);
  const [runError, setRunError] = useState("");
  const [runAttempt, setRunAttempt] = useState(0);
  const [history, setHistory] = useState<History | null>(null);
  const [historyError, setHistoryError] = useState("");
  const [historyAttempt, setHistoryAttempt] = useState(0);
  const [filterError, setFilterError] = useState("");
  const [offset, setOffset] = useState(0);
  const [{ from, to }, setRange] = useState({ from: "", to: "" });

  useEffect(() => {
    if (!farmId) return;
    const controller = new AbortController();
    getRuns(farmId, runOffset, controller.signal).then(
      (page) => {
        if (controller.signal.aborted) return;
        setRuns(page);
        setRunError("");
        setRunId(page.items[0]?.id ?? "");
      },
      (error: Error) => {
        if (!controller.signal.aborted) setRunError(error.message);
      },
    );
    return () => controller.abort();
  }, [farmId, runOffset, runAttempt]);

  useEffect(() => {
    if (!runId) return;
    const controller = new AbortController();
    getHistory(runId, offset, from, to, controller.signal).then(
      (data) => {
        if (controller.signal.aborted) return;
        setHistory(data);
        setHistoryError("");
      },
      (error: Error) => {
        if (!controller.signal.aborted) setHistoryError(error.message);
      },
    );
    return () => controller.abort();
  }, [runId, offset, from, to, historyAttempt]);

  function selectRun(id: string) {
    setRunId(id);
    setOffset(0);
    setHistory(null);
    setHistoryError("");
  }

  function selectFarm(id: string, page = 0) {
    if (id === farmId && page === runOffset) return;
    setFarmId(id);
    setRunOffset(page);
    setRuns(null);
    setRunError("");
    selectRun("");
  }

  function applyFilter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = { from: String(form.get("from")), to: String(form.get("to")) };
    if (next.from && next.to && next.from > next.to) {
      setFilterError(
        "Thời điểm bắt đầu phải trước hoặc bằng thời điểm kết thúc.",
      );
      return;
    }
    setFilterError("");
    if (offset === 0 && next.from === from && next.to === to) return;
    setOffset(0);
    setHistory(null);
    setHistoryError("");
    setRange(next);
  }

  if (!farms.length)
    return <p className="notice">Tạo nông trại để xem lịch sử.</p>;

  return (
    <section className="panel history-panel">
      <h2>Lịch sử từ PostgreSQL</h2>
      <div className="table-toolbar">
        <label>
          Nông trại
          <select
            value={farmId}
            onChange={(event) => selectFarm(event.target.value)}
          >
            {farms.map((farm) => (
              <option key={farm.id} value={farm.id}>
                {farm.name}
              </option>
            ))}
          </select>
        </label>
        {runs?.items.length ? (
          <label>
            Phiên mô phỏng
            <select
              value={runId}
              onChange={(event) => selectRun(event.target.value)}
            >
              {runs.items.map((run) => (
                <option key={run.id} value={run.id}>
                  {formatVietnamDateTime(run.created_at)} · {run.status} ·{" "}
                  {run.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>
      {runs && runs.total > 50 && (
        <div className="table-toolbar" aria-label="Phân trang phiên">
          <button
            className="button secondary"
            disabled={runOffset === 0}
            onClick={() => selectFarm(farmId, runOffset - 50)}
          >
            Phiên trước
          </button>
          <button
            className="button secondary"
            disabled={runOffset + 50 >= runs.total}
            onClick={() => selectFarm(farmId, runOffset + 50)}
          >
            Phiên tiếp
          </button>
        </div>
      )}
      {runError && (
        <div className="notice warning">
          <span role="alert">{runError}</span>
          <button
            className="button secondary"
            onClick={() => {
              setRunError("");
              setRunAttempt((attempt) => attempt + 1);
            }}
          >
            Thử lại danh sách phiên
          </button>
        </div>
      )}
      {!runs && !runError && <p role="status">Đang tải phiên mô phỏng…</p>}
      {runs && !runs.items.length && (
        <p className="notice">Chưa có phiên mô phỏng cho nông trại này.</p>
      )}
      {runId && (
        <>
          <p className="muted">
            Bộ lọc dùng giờ nhận số đo và giờ tạo lệnh ({VIETNAM_TIME_LABEL}).
          </p>
          <form className="table-toolbar" onSubmit={applyFilter}>
            <label>
              Từ (giờ nhận dữ liệu, {VIETNAM_TIME_LABEL})
              <input name="from" type="datetime-local" />
            </label>
            <label>
              Đến ({VIETNAM_TIME_LABEL})
              <input name="to" type="datetime-local" />
            </label>
            <button className="button secondary" type="submit">
              Lọc
            </button>
          </form>
          {filterError && (
            <p role="alert" className="notice warning">
              {filterError}
            </p>
          )}
          {historyError && (
            <div className="notice warning">
              <span role="alert">{historyError}</span>
              <button
                className="button secondary"
                onClick={() => {
                  setHistoryError("");
                  setHistoryAttempt((attempt) => attempt + 1);
                }}
              >
                Thử lại lịch sử
              </button>
              {offset > 0 && (
                <button
                  className="button secondary"
                  onClick={() => {
                    setHistoryError("");
                    setOffset(offset - 20);
                  }}
                >
                  Trang trước
                </button>
              )}
            </div>
          )}
          {!history && !historyError && <p role="status">Đang tải lịch sử…</p>}
          {history && (
            <>
              <h3>Số đo cảm biến</h3>
              {history.sensor_readings.length ? (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Thứ tự</th>
                        <th>Giờ mô phỏng ({VIETNAM_TIME_LABEL})</th>
                        {columns.map(([key, label]) => (
                          <th key={key}>{label}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {history.sensor_readings.map((reading) => (
                        <tr key={reading.event_id}>
                          <td>{reading.sequence}</td>
                          <td>{formatVietnamDateTime(reading.simulated_time)}</td>
                          {columns.map(([key]) => (
                            <td key={key}>
                              {reading.sensors[key]?.toLocaleString("vi-VN") ??
                                "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="muted">Không có số đo trên trang này.</p>
              )}
              <h3>Nhật ký lệnh</h3>
              {history.commands.length ? (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Lệnh</th>
                        <th>Trạng thái</th>
                        <th>Thời điểm tạo ({VIETNAM_TIME_LABEL})</th>
                      </tr>
                    </thead>
                    <tbody>
                      {history.commands.map((command) => (
                        <tr key={command.command_id}>
                          <td>{command.type}</td>
                          <td>{command.status}</td>
                          <td>{formatVietnamDateTime(command.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="muted">Không có lệnh trên trang này.</p>
              )}
              <div className="table-toolbar" aria-label="Phân trang lịch sử">
                <button
                  className="button secondary"
                  disabled={offset === 0}
                  onClick={() => {
                    setHistory(null);
                    setOffset(offset - 20);
                  }}
                >
                  Trang trước
                </button>
                <span>Trang {offset / 20 + 1}</span>
                <button
                  className="button secondary"
                  disabled={
                    history.commands.length < 20 &&
                    history.sensor_readings.length < 20
                  }
                  onClick={() => {
                    setHistory(null);
                    setOffset(offset + 20);
                  }}
                >
                  Trang tiếp
                </button>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
