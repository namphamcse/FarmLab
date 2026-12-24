"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Toast, type ToastNotice } from "./toast";
import { Icon, type IconName } from "./icon";
import { Modal } from "./modal";
import { FarmForm } from "@/features/farm-setup/components/farm-form";
import { FarmList } from "@/features/farm-setup/components/farm-list";
import { loadFarms, persistFarm, removeFarm } from "@/features/farm-setup/api";
import { ControlPanel } from "@/features/farm-control/components/control-panel";
import { SensorChart } from "@/features/simulations/components/sensor-chart";
import { HistoryView } from "@/features/history/components/history-view";
import { LiveHistory } from "@/features/history/components/live-history";
import { WorkerView } from "@/features/simulations/components/worker-view";
import { newCommandId } from "@/features/simulations/api";
import { FarmSimulationControls } from "@/features/simulations/components/farm-simulation-controls";
import {
  initialFarms,
  initialActivities,
  isFarmEditLocked,
  soilLabels,
  statusLabels,
  weatherLabels,
  type Activity,
  type Farm,
  type RunStatus,
  type View,
  type Weather,
} from "@/lib/demo-data";
import { VIETNAM_TIME_ZONE } from "@/lib/vietnam-time";

const navigation: { id: View; label: string; icon: IconName }[] = [
  { id: "overview", label: "Tổng quan", icon: "grid" },
  { id: "farms", label: "Nông trại", icon: "leaf" },
  { id: "controls", label: "Điều khiển", icon: "sliders" },
  { id: "history", label: "Lịch sử mô phỏng", icon: "clock" },
  { id: "workers", label: "Hệ thống Workers", icon: "server" },
];
const descriptions: Record<View, string> = {
  overview: "Một góc nhìn toàn cảnh, cho từng thay đổi nhỏ.",
  farms: "Tạo môi trường, nuôi dưỡng những ý tưởng mới.",
  controls: "Chủ động điều chỉnh môi trường nông trại của bạn.",
  history: "Nhìn lại mỗi phiên, hiểu thêm mỗi kết quả.",
  workers: "Theo dõi các nút xử lý trong hệ thống phân tán.",
};

export function FarmWorkspace({ demo = true }: { demo?: boolean }) {
  const [view, setView] = useState<View>(demo ? "overview" : "farms");
  const [farms, setFarms] = useState<Farm[]>(demo ? initialFarms : []);
  const [loadingFarms, setLoadingFarms] = useState(!demo);
  const [farmError, setFarmError] = useState("");
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [initialWeather, setInitialWeather] = useState<Record<string, Weather>>(
    () =>
      Object.fromEntries(initialFarms.map((item) => [item.id, item.weather])),
  );
  const [selectedId, setSelectedId] = useState(demo ? initialFarms[0].id : "");
  const [workerRun, setWorkerRun] = useState<{
    simulationId: string;
    farmId: string;
  }>();
  const [activities, setActivities] = useState<Activity[]>(
    demo ? initialActivities : [],
  );
  const [form, setForm] = useState<"new" | Farm | null>(null);
  const [toast, setToastState] = useState<ToastNotice | null>(null);
  const dismissToast = useCallback(() => setToastState(null), []);
  const sidebar = useRef<HTMLElement>(null);
  const pageTitle = useRef<HTMLHeadingElement>(null);
  function setToast(message: string) {
    // A new notification must restart the timer even when its text is identical.
    setToastState(message ? { message } : null);
  }
  const [help, setHelp] = useState(false);
  const [notifications, setNotifications] = useState(false);
  const [mobileMenu, setMobileMenu] = useState(false);
  const [query, setQuery] = useState("");
  const [farmFilter, setFarmFilter] = useState("all");
  const [resetConfirm, setResetConfirm] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Farm | null>(null);
  const [deletingFarm, setDeletingFarm] = useState(false);
  const farm = farms.find((item) => item.id === selectedId) ?? farms[0];
  const activeCount = farms.filter((item) => item.status === "running").length;
  const pausedCount = farms.filter((item) => item.status === "paused").length;
  const ownedCount = farms.filter(
    (item) => item.status === "running" || item.status === "paused",
  ).length;
  const assignedWorkers = new Set(
    farms.map((item) => item.worker).filter((worker): worker is string => Boolean(worker)),
  ).size;
  const assignedFarmsCount = farms.filter((item) => Boolean(item.worker)).length;
  const totalArea = farms.reduce((total, item) => total + item.area, 0);
  const formattedTotalArea = new Intl.NumberFormat("vi-VN", {
    maximumFractionDigits: 2,
  }).format(totalArea);
  const farmActivities = activities.filter(
    (activity) => activity.farmId === farm?.id,
  );
  const currentPage = navigation.find((item) => item.id === view)!;
  const title = currentPage.label;
  const filteredFarms = farms.filter(
    (item) =>
      item.name
        .toLocaleLowerCase("vi")
        .includes(query.toLocaleLowerCase("vi")) &&
      (farmFilter === "all" || item.status === farmFilter),
  );

  useEffect(() => {
    if (demo || form) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let first = true;
    async function syncFarms() {
      try {
        const items = await loadFarms(controller.signal);
        if (controller.signal.aborted) return;
        setFarms(items);
        setFarmError("");
      } catch (error) {
        if (!controller.signal.aborted && first && error instanceof Error) {
          setFarmError(error.message);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoadingFarms(false);
          first = false;
          if (view === "farms" || view === "overview") {
            timer = setTimeout(syncFarms, 5000);
          }
        }
      }
    }
    void syncFarms();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [demo, form, loadAttempt, view]);

  useEffect(() => {
    if (!mobileMenu) return;
    const previous = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const menu = sidebar.current;
    menu?.querySelector<HTMLButtonElement>("button")?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileMenu(false);
      if (event.key !== "Tab" || !menu) return;
      const buttons = Array.from(
        menu.querySelectorAll<HTMLButtonElement>("button:not(:disabled)"),
      );
      const first = buttons[0];
      const last = buttons[buttons.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    };
    const onResize = () => {
      if (window.innerWidth > 760) setMobileMenu(false);
    };
    menu?.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", onResize);
    return () => {
      menu?.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", onResize);
      document.body.style.overflow = previousOverflow;
      previous?.focus();
    };
  }, [mobileMenu]);

  function navigate(next: View) {
    setView(next);
    setMobileMenu(false);
  }
  function updateFarm(update: Partial<Farm>) {
    if (!farm) return;
    setFarms((items) =>
      items.map((item) =>
        item.id === farm.id ? { ...item, ...update } : item,
      ),
    );
  }
  function log(title: string, detail: string, kind: Activity["kind"]) {
    if (!farm) return;
    setActivities((items) => [
      {
        id: newCommandId(),
        farmId: farm.id,
        title,
        detail,
        kind,
        time: new Date().toLocaleTimeString("vi-VN", {
          hour: "2-digit",
          minute: "2-digit",
          timeZone: VIETNAM_TIME_ZONE,
        }),
      },
      ...items,
    ]);
  }
  function lifecycle(status: RunStatus) {
    if (!farm) return;
    const worker =
      farm.worker ??
      (farms.filter((item) => item.worker === "worker_01").length <=
      farms.filter((item) => item.worker === "worker_02").length
        ? "worker_01"
        : "worker_02");
    updateFarm({
      status,
      worker: status === "stopped" || status === "ready" ? null : worker,
    });
    log(
      status === "running"
        ? farm.status === "paused"
          ? "Tiếp tục phiên"
          : "Bắt đầu phiên"
        : status === "paused"
          ? "Tạm dừng phiên"
          : "Dừng phiên",
      "Thay đổi trạng thái demo",
      status === "running" ? "play" : "clock",
    );
    setToast(`${statusLabels[status]} · Trạng thái demo đã cập nhật`);
  }
  function reset() {
    if (!farm) return;
    updateFarm({
      status: "ready",
      worker: null,
      weather: initialWeather[farm.id] ?? farm.weather,
    });
    log("Đặt lại phiên", "Trở về trạng thái sẵn sàng · Demo", "clock");
    setResetConfirm(false);
    setToast("Đã đặt lại trạng thái phiên demo.");
  }
  function action(
    title: string,
    detail: string,
    kind: "water" | "leaf" | "sun",
    weather?: Weather,
  ) {
    if (farm?.status !== "running") return;
    if (weather) updateFarm({ weather });
    log(title, `${detail} · Demo`, kind);
    setToast(`Đã ghi thao tác demo: ${title.toLocaleLowerCase("vi")}.`);
  }
  async function saveFarm(next: Farm) {
    if (!demo)
      next = await persistFarm(next, form && form !== "new" ? form : undefined);
    setInitialWeather((items) => ({ ...items, [next.id]: next.weather }));
    setFarms((items) =>
      items.some((item) => item.id === next.id)
        ? items.map((item) => (item.id === next.id ? next : item))
        : [...items, next],
    );
    setSelectedId(next.id);
    setForm(null);
    setView("farms");
    setQuery("");
    setFarmFilter("all");
    setToast(demo ? "Đã lưu nông trại trong phiên demo." : "Đã lưu nông trại.");
  }
  async function confirmDeleteFarm() {
    if (!deleteTarget) return;
    setDeletingFarm(true);
    try {
      if (!demo) {
        await removeFarm(deleteTarget.id);
      }
      const deletedId = deleteTarget.id;
      const deletedName = deleteTarget.name;
      setFarms((items) => items.filter((item) => item.id !== deletedId));
      if (selectedId === deletedId) {
        setSelectedId("");
      }
      setDeleteTarget(null);
      setToast(`Đã xóa nông trại "${deletedName}".`);
    } catch (error) {
      setToast(
        error instanceof Error ? error.message : "Không thể xóa nông trại.",
      );
    } finally {
      setDeletingFarm(false);
    }
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Đến nội dung chính
      </a>
      {mobileMenu && (
        <button
          className="sidebar-backdrop"
          aria-label="Đóng menu"
          onClick={() => setMobileMenu(false)}
        />
      )}
      <aside
        id="workspace-navigation"
        ref={sidebar}
        className={`sidebar ${mobileMenu ? "open" : ""}`}
      >
        <button
          className="brand"
          onClick={() => navigate("overview")}
          aria-label="Virtual Farm Lab — Tổng quan"
        >
          <span className="brand-mark">
            <Icon name="leaf" size={25} />
          </span>
          <span>
            farmlab<span className="brand-dot">.</span>
            <small>VIRTUAL FARM LAB</small>
          </span>
        </button>
        <div className="workspace-label">KHÔNG GIAN LÀM VIỆC</div>
        <nav aria-label="Điều hướng chính">
          {navigation.map((item) => (
            <button
              key={item.id}
              className={`nav-item ${view === item.id ? "active" : ""}`}
              aria-current={view === item.id ? "page" : undefined}
              onClick={() => navigate(item.id)}
            >
              <span className="nav-icon">
                <Icon name={item.icon} size={17} />
              </span>
              <span>{item.label}</span>
              {item.id === "farms" && (
                <span className="nav-count">{farms.length}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          {demo && (
            <div className="lab-note">
              <span className="lab-note-icon">
                <Icon name="leaf" size={21} />
              </span>
              <h3>Không gian thử nghiệm</h3>
              <p>Khám phá nông nghiệp qua từng phiên mô phỏng.</p>
              <button onClick={() => setHelp(true)}>
                Tìm hiểu bản demo
                <Icon name="chevron" size={15} />
              </button>
            </div>
          )}
          {demo && (
            <div className="sidebar-status">
              <span className="status-dot" />
              <span>Chế độ giao diện demo</span>
              <span className="version">v0.1</span>
            </div>
          )}
          <div className="profile">
            <span className="avatar">FL</span>
            <div>
              <strong>Farm Lab Team</strong>
              <small>Không gian phát triển</small>
            </div>
          </div>
        </div>
      </aside>
      <div className="main-shell" inert={mobileMenu}>
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="icon-button mobile-menu"
              onClick={() => setMobileMenu(true)}
              aria-label="Mở menu"
              aria-expanded={mobileMenu}
              aria-controls="workspace-navigation"
            >
              <Icon name="menu" />
            </button>
            <span className="breadcrumb-icon">
              <Icon name={currentPage.icon} size={19} />
            </span>
            <div className="breadcrumb-copy">
              <span>Không gian làm việc</span>
              <strong>{title}</strong>
            </div>
          </div>
          <div className="topbar-actions">
            <Link
              href="/lab"
              className="button"
              style={{ padding: "6px 12px", fontSize: 13 }}
            >
              Lab kiểm thử
            </Link>
            {demo && (
              <>
                <span className="demo-pill">
                  <Icon name="leaf" size={15} />
                  Bản demo
                </span>
                <button
                  className="icon-button notification-button"
                  aria-label="Xem hoạt động gần đây"
                  onClick={() => setNotifications(true)}
                >
                  <Icon name="bell" />
                  <i />
                </button>
              </>
            )}
            <span className="avatar small">FL</span>
          </div>
        </header>
        <main id="main-content" className="main-content">
          <div className="page-heading">
            <div>
              <div className="eyebrow">
                VIRTUAL FARM LAB <span>/</span> WORKSPACE
              </div>
              <h1 ref={pageTitle} tabIndex={-1}>
                {title}
                {view === "overview" && (
                  <span className="heading-leaf">
                    <Icon name="leaf" size={29} />
                  </span>
                )}
              </h1>
              <p>{descriptions[view]}</p>
            </div>
            <button
              className="button primary"
              disabled={loadingFarms || !!farmError}
              onClick={() => setForm("new")}
            >
              <Icon name="plus" size={18} />
              Tạo nông trại
            </button>
          </div>

          {!demo && loadingFarms && (
            <p role="status" className="notice">
              Đang tải nông trại…
            </p>
          )}
          {!demo && farmError && (
            <div className="notice warning" role="alert">
              <span>{farmError}</span>
              <button
                className="button secondary"
                onClick={() => {
                  setFarmError("");
                  setLoadingFarms(true);
                  setLoadAttempt((value) => value + 1);
                }}
              >
                Thử lại
              </button>
            </div>
          )}

          {!demo && view === "overview" && farms.length > 0 && (
            <>
              <section className="summary-grid" aria-label="Tổng quan hệ thống">
                <Summary
                  icon="leaf"
                  color="green"
                  label="Tổng nông trại"
                  value={String(farms.length).padStart(2, "0")}
                  note={
                    pausedCount > 0
                      ? `${pausedCount} phiên đang tạm dừng`
                      : "Môi trường đang quản lý"
                  }
                />
                <Summary
                  icon="play"
                  color="blue"
                  label="Phiên đang chạy"
                  value={String(activeCount).padStart(2, "0")}
                  note={
                    ownedCount > 0
                      ? `${ownedCount} phiên đang mở`
                      : "Chưa có phiên chạy"
                  }
                />
                <Summary
                  icon="server"
                  color="purple"
                  label="Worker phụ trách"
                  value={String(assignedWorkers).padStart(2, "0")}
                  note={
                    assignedFarmsCount > 0
                      ? `${assignedFarmsCount} nông trại đã gán Worker`
                      : "Chưa gán Worker"
                  }
                />
                <Summary
                  icon="grid"
                  color="orange"
                  label="Tổng diện tích"
                  value={formattedTotalArea}
                  unit="m²"
                  note="Trên tất cả nông trại"
                />
              </section>
              <section
                className="panel overview-farms-panel"
                aria-label="Danh sách nông trại"
              >
                <div className="panel-heading">
                  <div>
                    <h2>Nông trại & phiên hoạt động</h2>
                    <p className="muted">
                      Theo dõi trạng thái các nông trại và mở nhanh phiên điều
                      khiển.
                    </p>
                  </div>
                  <span className="tag">{farms.length} nông trại</span>
                </div>
                <div className="overview-farm-list">
                  {farms.map((item) => {
                    const locked = isFarmEditLocked(item);
                    return (
                      <article
                        key={item.id}
                        className={`overview-farm-item${farm?.id === item.id ? " active" : ""}`}
                      >
                        <div className="overview-farm-info">
                          <div className="overview-farm-title">
                            <h3>{item.name}</h3>
                            <span
                              className={`badge ${item.hasPendingCommand ? "ready" : item.status}`}
                            >
                              <i />
                              {item.hasPendingCommand
                                ? "Đang chờ lệnh"
                                : statusLabels[item.status]}
                            </span>
                            {item.worker && (
                              <span className="tag mono">{item.worker}</span>
                            )}
                          </div>
                          <p>
                            {item.area} m² · {soilLabels[item.soil]} ·{" "}
                            {weatherLabels[item.weather]}
                          </p>
                          <p className="muted">
                            Độ ẩm ban đầu {item.moisture}% · Tốc độ {item.speed}×
                            · Seed {item.seed}
                          </p>
                        </div>
                        <div className="overview-farm-actions">
                          <button
                            className="button primary small-button"
                            onClick={() => {
                              setSelectedId(item.id);
                              setWorkerRun(undefined);
                              navigate("controls");
                            }}
                          >
                            Điều khiển
                          </button>
                          <button
                            className="button secondary small-button"
                            onClick={() => {
                              setSelectedId(item.id);
                              navigate("history");
                            }}
                          >
                            Lịch sử
                          </button>
                          <button
                            className="button secondary small-button"
                            disabled={locked}
                            title={
                              locked
                                ? "Chờ lệnh hoàn tất và dừng phiên đang chạy trước khi sửa"
                                : "Chỉnh sửa nông trại"
                            }
                            onClick={() => setForm(item)}
                          >
                            Sửa
                          </button>
                          <button
                            className="button secondary small-button"
                            disabled={locked}
                            title={
                              locked
                                ? "Dừng phiên đang chạy trước khi xóa"
                                : "Xóa nông trại"
                            }
                            style={{ color: locked ? undefined : "#b91c1c" }}
                            onClick={() => setDeleteTarget(item)}
                          >
                            Xóa
                          </button>
                        </div>
                      </article>
                    );
                  })}
                </div>
              </section>
            </>
          )}
          {!demo &&
            view === "overview" &&
            farms.length === 0 &&
            !loadingFarms &&
            !farmError && <p className="notice">Chưa có nông trại.</p>}
          {!demo && view === "controls" &&
            (farm ? (
              <FarmSimulationControls
                key={farm.id}
                farmId={farm.id}
                farms={farms}
                onFarmSelected={(farmId) => {
                  setSelectedId(farmId);
                  setWorkerRun(undefined);
                }}
                initialSimulationId={
                  workerRun?.farmId === farm.id ? workerRun.simulationId : undefined
                }
              />
            ) : (
              <p className="notice">
                {farmError || (loadingFarms ? "Đang tải nông trại…" : "Tạo một nông trại để bắt đầu mô phỏng.")}
              </p>
            ))}
          {!demo && view === "workers" && (
            <WorkerView
              farms={[]}
              onSelectSimulation={(simulationId, farmId) => {
                setSelectedId(farmId);
                setWorkerRun({ simulationId, farmId });
                navigate("controls");
              }}
            />
          )}

          {demo && view === "overview" && (
            <>
              <section className="welcome-banner">
                <div>
                  <span className="banner-eyebrow">
                    <span />
                    GROW IDEAS. UNDERSTAND NATURE.
                  </span>
                  <h2>
                    Nông trại ảo.
                    <br />
                    Những khám phá thật.
                  </h2>
                  <p>
                    Từ một hạt ý tưởng đến cả hệ sinh thái.
                    <br />
                    Cùng quan sát, thử nghiệm và tìm hiểu.
                  </p>
                  <button
                    className="banner-link"
                    onClick={() => navigate("farms")}
                  >
                    Khám phá nông trại
                    <Icon name="chevron" size={17} />
                  </button>
                </div>
                <FarmScene />
              </section>
              <section className="summary-grid" aria-label="Tổng quan hệ thống">
                <Summary
                  icon="leaf"
                  color="green"
                  label="Tổng nông trại"
                  value={String(farms.length).padStart(2, "0")}
                  note="Môi trường thử nghiệm"
                />
                <Summary
                  icon="play"
                  color="blue"
                  label="Phiên đang chạy"
                  value={String(activeCount).padStart(2, "0")}
                  note={`${ownedCount} phiên đang được gán Worker`}
                />
                <Summary
                  icon="server"
                  color="purple"
                  label="Workers khả dụng"
                  value="02"
                  note="Trạng thái minh họa"
                />
                <Summary
                  icon="grid"
                  color="orange"
                  label="Tổng diện tích"
                  value={String(
                    farms.reduce((total, item) => total + item.area, 0),
                  )}
                  unit="m²"
                  note="Trên tất cả nông trại"
                />
              </section>
            </>
          )}

          {demo && farm && (view === "overview" || view === "controls") && (
            <>
              <section className="farm-toolbar">
                <div className="farm-select-wrap">
                  <span className="selected-farm-icon">
                    <Icon name="leaf" size={22} />
                  </span>
                  <div>
                    <span className="field-eyebrow">NÔNG TRẠI ĐANG CHỌN</span>
                    <select
                      value={farm.id}
                      onChange={(event) => setSelectedId(event.target.value)}
                      aria-label="Chọn nông trại"
                    >
                      {farms.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <span className={`badge ${farm.status}`}>
                    <i />
                    {statusLabels[farm.status]}
                  </span>
                </div>
                <div className="run-controls">
                  <span className="speed-label">
                    <Icon name="clock" size={15} />
                    {farm.speed}×
                  </span>
                  {farm.status === "running" ? (
                    <button
                      className="button secondary small-button"
                      onClick={() => lifecycle("paused")}
                    >
                      <Icon name="pause" size={15} />
                      Tạm dừng
                    </button>
                  ) : (
                    <button
                      className="button primary small-button"
                      onClick={() => lifecycle("running")}
                    >
                      <Icon name="play" size={15} />
                      {farm.status === "paused" ? "Tiếp tục" : "Bắt đầu"}
                    </button>
                  )}
                  <button
                    className="icon-button bordered"
                    disabled={
                      farm.status === "ready" || farm.status === "stopped"
                    }
                    aria-label="Dừng mô phỏng"
                    title="Dừng mô phỏng"
                    onClick={() => lifecycle("stopped")}
                  >
                    <Icon name="stop" size={16} />
                  </button>
                  <button
                    className="icon-button bordered"
                    aria-label="Đặt lại mô phỏng"
                    title="Đặt lại mô phỏng"
                    onClick={() => setResetConfirm(true)}
                  >
                    <Icon name="reset" size={17} />
                  </button>
                </div>
              </section>
              {view === "overview" ? (
                <>
                  <div className="section-heading">
                    <h2>Môi trường nông trại</h2>
                    <span className="sample-label">
                      Dữ liệu minh họa · {soilLabels[farm.soil]} · {farm.area}{" "}
                      m²
                    </span>
                  </div>
                  <div className="sensor-grid">
                    <Sensor
                      icon="water"
                      color="blue"
                      label="Độ ẩm đất"
                      value={String(farm.moisture)}
                      unit="%"
                      note="Giá trị cấu hình mẫu"
                      bars
                    />
                    <Sensor
                      icon="temp"
                      color="orange"
                      label="Nhiệt độ"
                      value="28.5"
                      unit="°C"
                      note="Nhiệt độ không khí mẫu"
                    />
                    <Sensor
                      icon="sun"
                      color="yellow"
                      label="Ánh sáng"
                      value="58,000"
                      unit="lux"
                      note="Cường độ ánh sáng mẫu"
                    />
                    <Sensor
                      icon="cloud"
                      color="purple"
                      label="Độ ẩm không khí"
                      value="68"
                      unit="%"
                      note="Độ ẩm tương đối mẫu"
                    />
                  </div>
                  <div className="dashboard-grid">
                    <SensorChart />
                    <section className="panel soil-panel">
                      <div className="panel-heading">
                        <h2>Dinh dưỡng đất</h2>
                        <span className="tag">NPK</span>
                      </div>
                      <p className="muted">Hàm lượng mẫu trong lớp đất</p>
                      <div className="nutrient-list">
                        {[
                          {
                            symbol: "N",
                            label: "Nitrogen",
                            value: 120,
                            progress: "64%",
                            color: "green",
                          },
                          {
                            symbol: "P",
                            label: "Phosphorus",
                            value: 45,
                            progress: "40%",
                            color: "orange",
                          },
                          {
                            symbol: "K",
                            label: "Potassium",
                            value: 180,
                            progress: "78%",
                            color: "purple",
                          },
                        ].map((nutrient) => (
                          <div className="nutrient" key={nutrient.symbol}>
                            <div className="nutrient-row">
                              <span
                                className={`nutrient-symbol ${nutrient.color}`}
                              >
                                {nutrient.symbol}
                              </span>
                              <span>{nutrient.label}</span>
                              <strong>
                                {nutrient.value}
                                <small> mg/kg</small>
                              </strong>
                            </div>
                            <div className="nutrient-track">
                              <span
                                className={nutrient.color}
                                style={{ width: nutrient.progress }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                      <div className="soil-footer">
                        <Icon name="info" size={17} />
                        <span>Số liệu mẫu, chưa đánh giá tình trạng đất.</span>
                      </div>
                    </section>
                  </div>
                  <div className="dashboard-grid bottom-grid">
                    <ActivityPanel
                      activities={farmActivities.slice(0, 4)}
                      onAll={() => setNotifications(true)}
                    />
                    <section className="panel quick-panel">
                      <h2>Thao tác nhanh</h2>
                      <p className="muted">
                        Chăm sóc nông trại theo cách của bạn.
                      </p>
                      <div className="quick-actions">
                        <button
                          disabled={farm.status !== "running"}
                          onClick={() => action("Tưới nước", "50 lít", "water")}
                        >
                          <span className="sensor-icon blue">
                            <Icon name="water" />
                          </span>
                          <strong>Tưới 50 L</strong>
                        </button>
                        <button onClick={() => navigate("controls")}>
                          <span className="sensor-icon green">
                            <Icon name="leaf" />
                          </span>
                          <strong>Bón phân</strong>
                        </button>
                        <button onClick={() => navigate("controls")}>
                          <span className="sensor-icon orange">
                            <Icon name="sun" />
                          </span>
                          <strong>Thời tiết</strong>
                        </button>
                      </div>
                      <div className="mini-weather">
                        <span>
                          <Icon
                            name={farm.weather === "sunny" ? "sun" : "cloud"}
                            size={18}
                          />
                          {weatherLabels[farm.weather]}
                        </span>
                        <span>
                          <Icon name="wind" size={17} />
                          2.4 m/s
                        </span>
                        <span>
                          <Icon name="water" size={15} />0 mm/h
                        </span>
                      </div>
                      <p className="form-note">
                        Gió và lượng mưa là số liệu mẫu.
                      </p>
                    </section>
                  </div>
                </>
              ) : (
                <>
                  <ControlPanel key={farm.id} farm={farm} onAction={action} />
                  <ActivityPanel
                    activities={farmActivities.slice(0, 6)}
                    onAll={() => setNotifications(true)}
                  />
                </>
              )}
            </>
          )}

          {view === "farms" && !loadingFarms && !farmError && (
            <>
              <div className="table-toolbar farms-toolbar">
                {demo && (
                  <div
                    className="filter-tabs"
                    role="group"
                    aria-label="Lọc nông trại"
                  >
                    {[
                      { value: "all", text: "Tất cả" },
                      { value: "running", text: "Đang chạy" },
                      { value: "ready", text: "Sẵn sàng" },
                      { value: "paused", text: "Tạm dừng" },
                      { value: "stopped", text: "Đã dừng" },
                    ].map((item) => (
                      <button
                        key={item.value}
                        aria-pressed={farmFilter === item.value}
                        className={farmFilter === item.value ? "active" : ""}
                        onClick={() => setFarmFilter(item.value)}
                      >
                        {item.text}
                      </button>
                    ))}
                  </div>
                )}
                <label className="search-input">
                  <Icon name="search" size={18} />
                  <input
                    aria-label="Tìm nông trại"
                    placeholder="Tìm nông trại..."
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                  />
                </label>
              </div>
              {filteredFarms.length === 0 && (
                <div className="empty-state">
                  <Icon name="leaf" size={30} />
                  <h3>Không tìm thấy nông trại</h3>
                  <p>Thay đổi bộ lọc hoặc tạo một nông trại mới.</p>
                  <button
                    className="button secondary"
                    onClick={() => {
                      setQuery("");
                      setFarmFilter("all");
                    }}
                  >
                    Xóa bộ lọc
                  </button>
                </div>
              )}
              <FarmList
                farms={filteredFarms}
                selectedId={farm?.id ?? ""}
                demo={demo}
                onSelect={(item) => {
                  setSelectedId(item.id);
                  navigate("overview");
                }}
                onControl={(item) => {
                  setSelectedId(item.id);
                  setWorkerRun(undefined);
                  navigate("controls");
                  requestAnimationFrame(() => pageTitle.current?.focus());
                }}
                onEdit={setForm}
                onDelete={setDeleteTarget}
                onCreate={() => setForm("new")}
              />
            </>
          )}
          {view === "history" &&
            (demo ? (
              <HistoryView />
            ) : (
              !loadingFarms &&
              !farmError && (
                <LiveHistory farms={farms} selectedId={farm?.id ?? ""} />
              )
            ))}
          {demo && view === "workers" && <WorkerView farms={farms} demo />}
          <footer className="page-footer">
            <span>
              <Icon name="leaf" size={14} />
              Virtual Farm Lab
            </span>
            <span>Học từ mô phỏng. Hiểu từ trải nghiệm.</span>
            <span>UI Preview · 2026</span>
          </footer>
        </main>
      </div>
      {toast && <Toast notice={toast} onDismiss={dismissToast} />}
      {form && (
        <FarmForm
          demo={demo}
          farm={form === "new" ? undefined : form}
          onClose={() => setForm(null)}
          onSave={saveFarm}
        />
      )}
      {deleteTarget && (
        <Modal
          title="Xóa nông trại?"
          onClose={() => {
            if (!deletingFarm) setDeleteTarget(null);
          }}
        >
          <p className="modal-intro muted">
            Nông trại <strong>{deleteTarget.name}</strong> cùng toàn bộ lịch sử
            phiên mô phỏng và dữ liệu cảm biến liên quan sẽ bị xóa vĩnh viễn.
          </p>
          <div className="modal-actions">
            <button
              className="button secondary"
              disabled={deletingFarm}
              onClick={() => setDeleteTarget(null)}
            >
              Hủy
            </button>
            <button
              className="button primary"
              disabled={deletingFarm}
              style={{ background: "#b91c1c", borderColor: "#b91c1c" }}
              onClick={() => void confirmDeleteFarm()}
            >
              {deletingFarm ? "Đang xóa…" : "Xóa nông trại"}
            </button>
          </div>
        </Modal>
      )}
      {resetConfirm && farm && (
        <Modal
          title="Đặt lại phiên demo?"
          onClose={() => setResetConfirm(false)}
        >
          <p className="modal-intro muted">
            {farm.name} sẽ trở về trạng thái sẵn sàng và ngắt gán Worker. Nhật
            ký thao tác được giữ lại.
          </p>
          <div className="modal-actions">
            <button
              className="button secondary"
              onClick={() => setResetConfirm(false)}
            >
              Hủy
            </button>
            <button className="button primary" onClick={reset}>
              Đặt lại phiên
            </button>
          </div>
        </Modal>
      )}
      {demo && help && (
        <Modal
          title="Chào mừng đến với Farm Lab"
          onClose={() => setHelp(false)}
        >
          <div className="help-content">
            <p>Đây là bản giao diện tương tác để khám phá Virtual Farm Lab.</p>
            <ol>
              <li>Tạo nông trại với diện tích, loại đất và thời tiết riêng.</li>
              <li>Bắt đầu phiên demo và thử các nút điều khiển.</li>
              <li>Khám phá biểu đồ, lịch sử mẫu và màn hình Workers.</li>
            </ol>
            <div className="notice">
              <Icon name="info" />
              <span>
                Dữ liệu chỉ nằm trong phiên hiện tại và sẽ đặt lại khi tải lại
                trang. Chưa có mô phỏng hoặc lưu trữ thực.
              </span>
            </div>
          </div>
        </Modal>
      )}
      {demo && notifications && (
        <Modal
          title="Nhật ký hoạt động"
          onClose={() => setNotifications(false)}
        >
          <p className="muted modal-intro">
            Thao tác mẫu và các thay đổi trong phiên demo này.
          </p>
          <div className="notification-list">
            {activities.map((item) => (
              <div className="activity-row" key={item.id}>
                <span
                  className={`activity-icon ${item.kind === "water" ? "blue" : "green"}`}
                >
                  <Icon name={item.kind} size={18} />
                </span>
                <div>
                  <strong>{item.title}</strong>
                  <p>
                    {
                      farms.find((candidate) => candidate.id === item.farmId)
                        ?.name
                    }{" "}
                    · {item.detail}
                  </p>
                </div>
                <time>{item.time}</time>
              </div>
            ))}
          </div>
        </Modal>
      )}
    </div>
  );
}

function Summary({
  icon,
  color,
  label,
  value,
  note,
  unit,
}: {
  icon: IconName;
  color: string;
  label: string;
  value: string;
  note: string;
  unit?: string;
}) {
  return (
    <article className="panel summary-card">
      <div className="summary-label">
        <span>{label}</span>
        <span className={`summary-icon ${color}`}>
          <Icon name={icon} size={18} />
        </span>
      </div>
      <div className="summary-value">
        {value}
        <small>{unit}</small>
      </div>
      <p>{note}</p>
    </article>
  );
}

function Sensor({
  icon,
  color,
  label,
  value,
  unit,
  note,
  bars,
}: {
  icon: IconName;
  color: string;
  label: string;
  value: string;
  unit: string;
  note: string;
  bars?: boolean;
}) {
  return (
    <article className="panel sensor-card">
      <div className="sensor-top">
        <span className={`sensor-icon ${color}`}>
          <Icon name={icon} />
        </span>
        <span>{label}</span>
      </div>
      <div className="sensor-value">
        {value}
        <small>{unit}</small>
      </div>
      <div className="sensor-bottom">
        <span>{note}</span>
        {bars && (
          <span className="mini-bars" aria-hidden="true">
            {[7, 10, 8, 14, 12, 18, 16, 22].map((height, index) => (
              <i key={index} style={{ height }} />
            ))}
          </span>
        )}
      </div>
    </article>
  );
}

function ActivityPanel({
  activities,
  onAll,
}: {
  activities: Activity[];
  onAll: () => void;
}) {
  return (
    <section className="panel activity-panel">
      <div className="panel-heading">
        <h2>Hoạt động gần đây</h2>
        <button className="text-button" onClick={onAll}>
          Xem tất cả
          <Icon name="chevron" size={14} />
        </button>
      </div>
      {activities.length ? (
        activities.map((item) => (
          <div className="activity-row" key={item.id}>
            <span
              className={`activity-icon ${item.kind === "water" ? "blue" : item.kind === "sun" ? "orange" : "green"}`}
            >
              <Icon name={item.kind} size={17} />
            </span>
            <div>
              <strong>{item.title}</strong>
              <p>{item.detail}</p>
            </div>
            <time>{item.time}</time>
          </div>
        ))
      ) : (
        <div className="empty-state compact">
          <Icon name="clock" size={26} />
          <p>Chưa có hoạt động. Bắt đầu phiên để khám phá.</p>
        </div>
      )}
    </section>
  );
}

function FarmScene() {
  return (
    <div className="farm-scene" aria-hidden="true">
      <svg viewBox="0 0 500 270" fill="none">
        <circle cx="378" cy="71" r="30" fill="#e9cf7c" />
        <path d="M0 215C110 83 257 85 500 184V270H0Z" fill="#467b59" />
        <path d="M0 245C152 127 287 140 500 224V270H0Z" fill="#70a56e" />
        <path
          d="M70 270c123-103 250-121 430-71M131 270c101-82 222-102 369-62M205 270c82-60 168-72 295-45M292 270c62-37 124-46 208-29M391 270c35-15 66-19 109-13"
          stroke="#b9cb86"
          strokeWidth="13"
        />
        <path d="M0 196c94-32 181-4 255 74H0Z" fill="#285944" />
        <path
          d="m0 223 105 47M0 249l49 21M48 195l145 75"
          stroke="#4f8560"
          strokeWidth="12"
        />
        <path d="M227 154v-53h79v53" fill="#d9e4bc" />
        <path d="m213 104 53-45 54 45Z" fill="#e5b388" />
        <path d="m266 59 54 45h-15l-39-33-39 33h-14Z" fill="#f0caa7" />
        <path d="M256 154v-34h21v34" fill="#427056" />
        <path d="M286 112h12v14h-12M235 112h12v14h-12" fill="#749e7e" />
        <path d="M172 167v-50M345 170v-47" stroke="#b9c899" strokeWidth="6" />
        <path
          d="M151 132c-12-38 25-67 39-28 24 25 7 45-15 43-17 6-27-2-24-15Z"
          fill="#91b881"
        />
        <path
          d="M327 136c-12-37 24-66 38-28 23 24 8 43-15 41-16 6-26-2-23-13Z"
          fill="#a9c58f"
        />
        <path
          d="M64 64c9-7 15-7 23 0m3 0c9-7 15-7 23 0M165 47c7-5 11-5 17 0m2 0c7-5 11-5 17 0"
          stroke="#96b29a"
          strokeWidth="2"
          strokeLinecap="round"
        />
      </svg>
      <div className="scene-chip">
        <span className="status-dot" />
        Mỗi nông trại, một hệ sinh thái
      </div>
    </div>
  );
}
