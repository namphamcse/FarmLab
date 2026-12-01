"use client";

import { useState } from "react";
import { Icon } from "@/components/icon";
import { runHistory } from "@/lib/demo-data";

export function HistoryView() {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const rows = runHistory.filter(
    (row) =>
      `${row.id} ${row.farm} ${row.scenario}`
        .toLocaleLowerCase("vi")
        .includes(query.toLocaleLowerCase("vi")) &&
      (status === "all" || row.status === status),
  );
  function download() {
    const data = [
      [
        "Phiên",
        "Nông trại",
        "Kịch bản",
        "Thời lượng",
        "Nước",
        "Trạng thái",
        "Ngày",
      ],
      ...rows.map((row) => [
        row.id,
        row.farm,
        row.scenario,
        row.duration,
        row.water,
        row.status,
        row.date,
      ]),
    ];
    const csv =
      "\uFEFF" +
      data
        .map((row) =>
          row.map((value) => `"${value.replaceAll('"', '""')}"`).join(","),
        )
        .join("\r\n");
    const url = URL.createObjectURL(
      new Blob([csv], { type: "text/csv;charset=utf-8;" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "virtual-farm-history-demo.csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section className="panel history-panel">
      <div className="panel-heading">
        <div>
          <h2>Các phiên mô phỏng</h2>
          <p className="muted">Dữ liệu mẫu để khám phá giao diện lịch sử.</p>
        </div>
        <button
          className="button secondary"
          onClick={download}
          disabled={rows.length === 0}
        >
          <Icon name="download" size={17} />
          Xuất CSV mẫu
        </button>
      </div>
      <div className="table-toolbar">
        <label className="search-input">
          <Icon name="search" size={18} />
          <input
            placeholder="Tìm phiên hoặc nông trại..."
            aria-label="Tìm lịch sử"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <select
          aria-label="Lọc trạng thái phiên"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          <option value="all">Tất cả trạng thái</option>
          <option>Hoàn tất</option>
          <option>Đã dừng</option>
        </select>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Phiên / Ngày</th>
              <th>Nông trại</th>
              <th>Kịch bản</th>
              <th>Thời lượng</th>
              <th>Lượng nước</th>
              <th>Trạng thái</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>
                  <strong className="mono">{row.id}</strong>
                  <small>{row.date}</small>
                </td>
                <td>{row.farm}</td>
                <td>{row.scenario}</td>
                <td>{row.duration}</td>
                <td>{row.water}</td>
                <td>
                  <span
                    className={`badge ${row.status === "Hoàn tất" ? "running" : "stopped"}`}
                  >
                    {row.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && (
        <div className="empty-state">
          <Icon name="search" size={32} />
          <h3>Không tìm thấy phiên</h3>
          <p>Thử tên nông trại khác hoặc thay đổi bộ lọc.</p>
          <button
            className="button secondary"
            onClick={() => {
              setQuery("");
              setStatus("all");
            }}
          >
            Xóa bộ lọc
          </button>
        </div>
      )}
      <div className="table-footer">
        {rows.length} phiên mẫu · CSV chỉ chứa các hàng đang hiển thị
      </div>
    </section>
  );
}
