"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/icon";
import {
  createFarmSimulation,
  listFarmSimulations,
} from "@/features/simulations/api";
import { SimulationLivePanel } from "@/features/simulations/components/simulation-live-panel";
import { WorkerView } from "@/features/simulations/components/worker-view";
import type { FarmRunSummary } from "@/features/simulations/types";

export default function SimulationsConsolePage() {
  const [farmIdInput, setFarmIdInput] = useState("");
  const [simulationIdInput, setSimulationIdInput] = useState("");
  const [activeSimulationId, setActiveSimulationId] = useState<string | null>(
    null,
  );
  const [farmRuns, setFarmRuns] = useState<FarmRunSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);

  async function handleCreateAndStart() {
    const trimmedFarmId = farmIdInput.trim();
    if (!trimmedFarmId) {
      setBannerError("Vui lòng nhập UUID farm_id trước khi tạo phiên.");
      return;
    }
    setBusy(true);
    setBannerError(null);
    try {
      const created = await createFarmSimulation(trimmedFarmId);
      setSimulationIdInput(created.simulation_id);
      setActiveSimulationId(created.simulation_id);
    } catch (err) {
      setBannerError(
        err instanceof Error
          ? err.message
          : "Không thể khởi tạo phiên mô phỏng mới.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadFarmRuns() {
    const trimmedFarmId = farmIdInput.trim();
    if (!trimmedFarmId) {
      setBannerError("Vui lòng nhập UUID farm_id để tra cứu danh sách phiên.");
      return;
    }
    setBusy(true);
    setBannerError(null);
    try {
      const res = await listFarmSimulations(trimmedFarmId, { limit: 20 });
      setFarmRuns(res.items);
      if (res.items.length > 0 && !activeSimulationId) {
        setSimulationIdInput(res.items[0].simulation_id);
        setActiveSimulationId(res.items[0].simulation_id);
      }
    } catch (err) {
      setBannerError(
        err instanceof Error
          ? err.message
          : "Không thể tải danh sách phiên của nông trại.",
      );
    } finally {
      setBusy(false);
    }
  }

  function handleConnectExisting() {
    const trimmed = simulationIdInput.trim().toLowerCase();
    if (!trimmed) {
      setBannerError("Vui lòng nhập UUID simulation_id để kết nối.");
      return;
    }
    setBannerError(null);
    setActiveSimulationId(trimmed);
  }

  return (
    <div className="min-h-screen bg-[#f6f8f7] px-4 py-8 sm:px-8">
      <div className="mx-auto max-w-6xl space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="eyebrow">
              VIRTUAL FARM LAB <span>/</span> F3 LIVE CONSOLE
            </div>
            <h1 className="text-2xl font-bold mt-1">
              Điều khiển Phiên, Giám sát Workers &amp; Realtime
            </h1>
            <p className="muted">
              Bảng điều khiển trực tiếp kết nối REST API &amp; WebSocket{" "}
              <code>/ws/simulations/&#123;id&#125;</code>.
            </p>
          </div>
          <Link href="/" className="button secondary small-button">
            <Icon name="grid" size={16} />
            Về Workspace chính
          </Link>
        </header>

        {bannerError && (
          <div className="notice" role="alert">
            <Icon name="info" size={18} />
            <span>{bannerError}</span>
          </div>
        )}

        <section className="panel space-y-4">
          <h2>1. Khởi tạo hoặc Chọn Phiên mô phỏng</h2>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="space-y-2">
              <label
                htmlFor="f3-farm-id"
                className="block text-xs font-semibold uppercase tracking-wide text-[#728078]"
              >
                Farm ID (UUID trong bảng farms)
              </label>
              <div className="flex flex-wrap gap-2">
                <input
                  id="f3-farm-id"
                  type="text"
                  value={farmIdInput}
                  onChange={(e) => setFarmIdInput(e.target.value)}
                  placeholder="vd: acb83f9f-f078-4c42-b514-445ea19802b6"
                  className="mono flex-1 min-w-[240px] rounded-lg border border-[#d6e0d9] bg-white px-3 py-2 text-sm"
                />
                <button
                  type="button"
                  className="button primary small-button"
                  disabled={busy}
                  onClick={() => void handleCreateAndStart()}
                >
                  <Icon name="play" size={15} />
                  Tạo &amp; Start
                </button>
                <button
                  type="button"
                  className="button secondary small-button"
                  disabled={busy}
                  onClick={() => void handleLoadFarmRuns()}
                >
                  <Icon name="search" size={15} />
                  Tra cứu phiên
                </button>
              </div>
            </div>

            <div className="space-y-2">
              <label
                htmlFor="f3-sim-id"
                className="block text-xs font-semibold uppercase tracking-wide text-[#728078]"
              >
                Simulation ID (UUID phiên hiện có)
              </label>
              <div className="flex flex-wrap gap-2">
                <input
                  id="f3-sim-id"
                  type="text"
                  value={simulationIdInput}
                  onChange={(e) => setSimulationIdInput(e.target.value)}
                  placeholder="vd: bb04a714-d2f3-4989-b414-a6eafb7bb240"
                  className="mono flex-1 min-w-[240px] rounded-lg border border-[#d6e0d9] bg-white px-3 py-2 text-sm"
                />
                <button
                  type="button"
                  className="button secondary small-button"
                  disabled={busy}
                  onClick={handleConnectExisting}
                >
                  <Icon name="sliders" size={15} />
                  Theo dõi phiên
                </button>
              </div>
            </div>
          </div>

          {farmRuns.length > 0 && (
            <div className="pt-2">
              <div className="muted text-xs mb-2">
                Các phiên gần đây của Farm ({farmRuns.length}):
              </div>
              <div className="flex flex-wrap gap-2">
                {farmRuns.map((item) => (
                  <button
                    key={item.simulation_id}
                    type="button"
                    className={`button small-button ${
                      activeSimulationId === item.simulation_id
                        ? "primary"
                        : "secondary"
                    }`}
                    onClick={() => {
                      setSimulationIdInput(item.simulation_id);
                      setActiveSimulationId(item.simulation_id);
                    }}
                  >
                    <span className="mono">
                      {item.simulation_id.slice(0, 8)}…
                    </span>{" "}
                    · {item.status}
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>

        <SimulationLivePanel
          simulationId={activeSimulationId}
          onSimulationSwitched={(nextRun) => {
            setSimulationIdInput(nextRun.simulation_id);
            setActiveSimulationId(nextRun.simulation_id);
          }}
        />

        <section className="space-y-3">
          <h2 className="text-lg font-semibold">
            2. Giám sát Hệ thống Workers (<code>GET /api/workers</code>)
          </h2>
          <WorkerView
            farms={[]}
            onSelectSimulation={(simId) => {
              setSimulationIdInput(simId);
              setActiveSimulationId(simId);
            }}
          />
        </section>
      </div>
    </div>
  );
}
