"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { resolveApiBaseUrl } from "@/features/simulations/api";

interface LabWorker {
  worker_id: string;
  online: boolean;
  broker_connected?: boolean;
  heartbeat_stale?: boolean;
  last_seen_at: string | null;
  active_run_count: number;
}

interface LabFailoverItem {
  farm_id: string;
  old_simulation_id: string;
  old_worker_id: string | null;
  stopped_at: string | null;
  new_simulation_id: string | null;
  new_worker_id: string | null;
  new_status: string | null;
}

interface LabOverview {
  workers: LabWorker[];
  counts: {
    total_farms: number;
    running: number;
    paused: number;
    ready: number;
    stopped: number;
    stopped_worker_lost: number;
  };
  recent_failovers: LabFailoverItem[];
  broker: {
    reachable: boolean;
    queue: string;
    messages: number;
    messages_ready: number;
    messages_unacknowledged: number;
    consumers: number;
    note?: string;
  };
}

export default function LabPage() {
  const [overview, setOverview] = useState<LabOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [burstCount, setBurstCount] = useState(100);

  const fetchOverview = useCallback(async () => {
    try {
      const resp = await fetch(`${resolveApiBaseUrl()}/api/lab/overview`, {
        cache: "no-store",
      });
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const data = (await resp.json()) as LabOverview;
      setOverview(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không kết nối được API");
    }
  }, []);

  useEffect(() => {
    void fetchOverview();
    const timer = window.setInterval(() => {
      void fetchOverview();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [fetchOverview]);

  async function triggerBurst(count: number) {
    setBusy(true);
    setMessage(null);
    try {
      const resp = await fetch(`${resolveApiBaseUrl()}/api/lab/burst`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          count,
          speed_multiplier: 60,
          prefix: "Lab Burst",
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }
      const split = Object.entries(data.per_worker || {})
        .map(([k, v]) => `${k}: ${v}`)
        .join(", ");
      setMessage(
        `Đã phát lệnh START cho ${data.published}/${data.requested} vườn (${split}).`,
      );
      await fetchOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lỗi chạy burst");
    } finally {
      setBusy(false);
    }
  }

  async function triggerStopAll() {
    setBusy(true);
    setMessage(null);
    try {
      const resp = await fetch(`${resolveApiBaseUrl()}/api/lab/stop-all`, {
        method: "POST",
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }
      setMessage(`Đã gửi lệnh STOP cho ${data.published}/${data.targeted} phiên.`);
      await fetchOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lỗi dừng toàn bộ phiên");
    } finally {
      setBusy(false);
    }
  }

  async function triggerCleanupBurst() {
    if (
      !window.confirm(
        'Dừng và xóa toàn bộ nông trại kiểm thử bắt đầu bằng "Lab Burst"? (Các nông trại bạn tự tạo sẽ được giữ nguyên)',
      )
    ) {
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const resp = await fetch(`${resolveApiBaseUrl()}/api/lab/cleanup-burst`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prefix: "Lab Burst" }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }
      setMessage(
        `Đã dọn sạch ${data.deleted_farms} nông trại "${data.prefix}" (đã gửi lệnh dừng ${data.stopped_runs} phiên đang chạy).`,
      );
      await fetchOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lỗi dọn farm Lab Burst");
    } finally {
      setBusy(false);
    }
  }

  const onlineWorkers = overview?.workers.filter((w) => w.online).length ?? 0;

  return (
    <div style={{ maxWidth: 1120, margin: "0 auto", padding: "24px 20px 64px" }}>
      <header
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 16,
          flexWrap: "wrap",
          marginBottom: 24,
        }}
      >
        <div>
          <div style={{ fontSize: 12, fontWeight: 700, opacity: 0.65, letterSpacing: 1 }}>
            VIRTUAL FARM LAB / DISTRIBUTED CHAOS & BENCHMARK
          </div>
          <h1 style={{ margin: "6px 0 4px", fontSize: 28 }}>Phòng lab kiểm thử (T1, T2, T9)</h1>
          <p style={{ margin: 0, opacity: 0.75 }}>
            Tự động làm mới mỗi 2 giây. Dùng chung trạng thái giữa các tab và các node VM.
          </p>
        </div>
        <Link href="/" className="button">
          ← Về Workspace
        </Link>
      </header>

      {error && (
        <div className="notice warning" role="alert" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}
      {message && (
        <div className="notice" role="status" style={{ marginBottom: 16 }}>
          {message}
        </div>
      )}

      {/* Summary KPIs */}
      <section
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
          gap: 12,
          marginBottom: 20,
        }}
      >
        {[
          { label: "Workers Online", value: `${onlineWorkers} / ${overview?.workers.length ?? 0}` },
          { label: "Phiên RUNNING", value: overview?.counts.running ?? 0 },
          { label: "Phiên READY / PAUSED", value: `${overview?.counts.ready ?? 0} / ${overview?.counts.paused ?? 0}` },
          { label: "STOPPED (worker_lost)", value: overview?.counts.stopped_worker_lost ?? 0 },
          { label: "Tổng nông trại", value: overview?.counts.total_farms ?? 0 },
        ].map((card) => (
          <div
            key={card.label}
            style={{
              border: "1px solid #d7e2dc",
              borderRadius: 12,
              padding: 16,
              background: "#fff",
            }}
          >
            <div style={{ fontSize: 12, opacity: 0.7 }}>{card.label}</div>
            <div style={{ fontSize: 24, fontWeight: 700, marginTop: 4 }}>{card.value}</div>
          </div>
        ))}
      </section>

      {/* T1 Burst Control */}
      <section
        style={{
          border: "1px solid #d7e2dc",
          borderRadius: 12,
          padding: 18,
          background: "#fff",
          marginBottom: 20,
        }}
      >
        <h2 style={{ margin: "0 0 8px", fontSize: 18 }}>
          T1 — Chạy đồng loạt nhiều vườn & cân bằng tải 4 Worker
        </h2>
        <p style={{ margin: "0 0 12px", fontSize: 14, opacity: 0.8 }}>
          Tạo và gửi lệnh <code>SIMULATION_START</code> đồng loạt, phân tải đều cho tất cả worker đang online.
        </p>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <select
            value={burstCount}
            onChange={(e) => setBurstCount(Number(e.target.value))}
            disabled={busy}
            style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid #c6d4cd" }}
          >
            <option value={10}>10 vườn</option>
            <option value={50}>50 vườn</option>
            <option value={100}>100 vườn</option>
            <option value={150}>150 vườn</option>
          </select>
          <button
            className="button primary"
            disabled={busy || onlineWorkers === 0}
            onClick={() => void triggerBurst(burstCount)}
          >
            {busy ? "Đang gửi..." : `Chạy ${burstCount} vườn cùng lúc`}
          </button>
          <button
            className="button"
            disabled={busy}
            onClick={() => void triggerStopAll()}
          >
            Dừng toàn bộ phiên đang chạy
          </button>
          <button
            className="button"
            disabled={busy}
            onClick={() => void triggerCleanupBurst()}
            style={{ color: "#b91c1c", borderColor: "#fca5a5" }}
          >
            Dọn sạch farm Lab Burst
          </button>
        </div>
      </section>

      {/* Worker Grid */}
      <section
        style={{
          border: "1px solid #d7e2dc",
          borderRadius: 12,
          padding: 18,
          background: "#fff",
          marginBottom: 20,
        }}
      >
        <h2 style={{ margin: "0 0 12px", fontSize: 18 }}>
          T2 — Trạng thái cụm Workers (tất cả node nối chung RabbitMQ)
        </h2>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
            gap: 12,
          }}
        >
          {(overview?.workers ?? []).length === 0 ? (
            <p style={{ opacity: 0.7 }}>Chưa có worker nào gửi heartbeat.</p>
          ) : (
            overview?.workers.map((w) => (
              <div
                key={w.worker_id}
                style={{
                  border: `1px solid ${w.online ? "#86efac" : "#fca5a5"}`,
                  background: w.online ? "#f0fdf4" : "#fef2f2",
                  borderRadius: 10,
                  padding: 14,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong>{w.worker_id}</strong>
                  <span
                    style={{
                      fontSize: 12,
                      fontWeight: 700,
                      color: w.online ? "#15803d" : "#b91c1c",
                    }}
                  >
                    {w.online
                      ? w.heartbeat_stale
                        ? "ONLINE (Broker)"
                        : "ONLINE"
                      : "OFFLINE"}
                  </span>
                </div>
                <div style={{ marginTop: 8, fontSize: 14 }}>
                  Số phiên đang giữ: <strong>{w.active_run_count}</strong>
                </div>
                <div style={{ marginTop: 4, fontSize: 12, opacity: 0.7 }}>
                  Heartbeat cuối: {w.last_seen_at ? new Date(w.last_seen_at).toLocaleTimeString("vi-VN") : "—"}
                </div>
                {w.online && w.heartbeat_stale && (
                  <div style={{ marginTop: 4, fontSize: 11, color: "#15803d" }}>
                    Đang chạy — Consumer tắt, dữ liệu đệm ở RabbitMQ
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </section>

      {/* T9 RabbitMQ Backlog */}
      <section
        style={{
          border: "1px solid #d7e2dc",
          borderRadius: 12,
          padding: 18,
          background: "#fff",
          marginBottom: 20,
        }}
      >
        <h2 style={{ margin: "0 0 8px", fontSize: 18 }}>
          T9 — Giám sát Backlog Queue <code>farm.events.persist</code>
        </h2>
        <p style={{ margin: "0 0 12px", fontSize: 14, opacity: 0.8 }}>
          Khi bạn chạy <code>docker stop telemetry-consumer</code> trên cả VM1 & VM2 trong 30 giây, số bản tin chờ sẽ tăng dần. Khi bật lại, queue xả về 0 mà không mất dữ liệu.
        </p>
        {overview?.broker.reachable ? (
          <div style={{ display: "flex", gap: 24, flexWrap: "wrap" }}>
            <div>
              <div style={{ fontSize: 12, opacity: 0.7 }}>Messages tổng</div>
              <div style={{ fontSize: 28, fontWeight: 700 }}>{overview.broker.messages}</div>
            </div>
            <div>
              <div style={{ fontSize: 12, opacity: 0.7 }}>Ready (chờ xử lý)</div>
              <div style={{ fontSize: 28, fontWeight: 700 }}>{overview.broker.messages_ready}</div>
            </div>
            <div>
              <div style={{ fontSize: 12, opacity: 0.7 }}>Unacked</div>
              <div style={{ fontSize: 28, fontWeight: 700 }}>{overview.broker.messages_unacknowledged}</div>
            </div>
            <div>
              <div style={{ fontSize: 12, opacity: 0.7 }}>Consumers đang nối</div>
              <div style={{ fontSize: 28, fontWeight: 700 }}>{overview.broker.consumers}</div>
            </div>
          </div>
        ) : (
          <p style={{ opacity: 0.75, margin: 0 }}>
            Chưa kết nối được RabbitMQ Management API ({overview?.broker.note ?? "kiểm tra RABBITMQ_MGMT_URL"}).
          </p>
        )}
      </section>

      {/* Auto-Failover History */}
      <section
        style={{
          border: "1px solid #d7e2dc",
          borderRadius: 12,
          padding: 18,
          background: "#fff",
        }}
      >
        <h2 style={{ margin: "0 0 12px", fontSize: 18 }}>
          Lịch sử Auto-Failover (Worker chết → Chuyển sang Worker còn sống)
        </h2>
        {(overview?.recent_failovers ?? []).length === 0 ? (
          <p style={{ opacity: 0.7, margin: 0 }}>
            Chưa có sự kiện <code>worker_lost</code> nào. Dừng thật 1 worker (vd <code>worker-1</code>) và chờ ~15–20 giây để xem kết quả.
          </p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead>
                <tr style={{ textAlign: "left", borderBottom: "1px solid #d7e2dc" }}>
                  <th style={{ padding: "8px 6px" }}>Worker cũ</th>
                  <th style={{ padding: "8px 6px" }}>Phiên cũ (lost)</th>
                  <th style={{ padding: "8px 6px" }}>Worker mới</th>
                  <th style={{ padding: "8px 6px" }}>Phiên mới</th>
                  <th style={{ padding: "8px 6px" }}>Trạng thái mới</th>
                </tr>
              </thead>
              <tbody>
                {overview?.recent_failovers.map((item) => (
                  <tr key={item.old_simulation_id} style={{ borderBottom: "1px solid #eef2f0" }}>
                    <td style={{ padding: "8px 6px" }}>{item.old_worker_id ?? "—"}</td>
                    <td style={{ padding: "8px 6px" }}>
                      <Link href={`/simulations?id=${item.old_simulation_id}`}>
                        {item.old_simulation_id.slice(0, 8)}…
                      </Link>
                    </td>
                    <td style={{ padding: "8px 6px", fontWeight: 700 }}>{item.new_worker_id ?? "Chưa có"}</td>
                    <td style={{ padding: "8px 6px" }}>
                      {item.new_simulation_id ? (
                        <Link href={`/simulations?id=${item.new_simulation_id}`}>
                          {item.new_simulation_id.slice(0, 8)}…
                        </Link>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td style={{ padding: "8px 6px" }}>{item.new_status ?? "STOPPED"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
