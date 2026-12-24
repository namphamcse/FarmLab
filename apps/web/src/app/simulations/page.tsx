"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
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

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const idParam = params.get("id")?.trim().toLowerCase();
    if (idParam) {
      setSimulationIdInput(idParam);
      setActiveSimulationId(idParam);
    }
  }, []);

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
    <main className="min-h-screen px-4 py-8 sm:px-8">
      <div className="simulation-stack mx-auto max-w-6xl">
        <header className="simulation-section-heading">
          <h1 className="text-2xl font-bold">Điều khiển mô phỏng</h1>
          <Link href="/" className="button secondary small-button">
            <Icon name="grid" size={16} />
            Về trang chính
          </Link>
        </header>

        {bannerError && (
          <div className="notice" role="alert">
            <Icon name="info" size={18} />
            <span>{bannerError}</span>
          </div>
        )}

        <section className="panel simulation-picker space-y-4">
          <h2>Mở phiên theo mã</h2>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="space-y-2">
              <label
                htmlFor="f3-farm-id"
                className="block text-xs font-semibold uppercase tracking-wide text-[#728078]"
              >
                Mã nông trại
              </label>
              <div className="flex flex-wrap gap-2">
                <input
                  id="f3-farm-id"
                  type="text"
                  value={farmIdInput}
                  onChange={(e) => setFarmIdInput(e.target.value)}
                  placeholder="vd: acb83f9f-f078-4c42-b514-445ea19802b6"
                  className="mono min-w-0 basis-full"
                />
                <button
                  type="button"
                  className="button primary small-button"
                  disabled={busy}
                  onClick={() => void handleCreateAndStart()}
                >
                  <Icon name="play" size={15} />
                  Tạo và bắt đầu phiên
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
                Mã phiên mô phỏng
              </label>
              <div className="flex flex-wrap gap-2">
                <input
                  id="f3-sim-id"
                  type="text"
                  value={simulationIdInput}
                  onChange={(e) => setSimulationIdInput(e.target.value)}
                  placeholder="vd: bb04a714-d2f3-4989-b414-a6eafb7bb240"
                  className="mono min-w-0 basis-full"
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
                Phiên gần đây của nông trại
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
          <h2 className="text-lg font-semibold">Hệ thống Workers</h2>
          <WorkerView
            farms={[]}
            onSelectSimulation={(simId) => {
              setSimulationIdInput(simId);
              setActiveSimulationId(simId);
            }}
          />
        </section>
      </div>
    </main>
  );
}
