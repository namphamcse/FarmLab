import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FarmWorkspace } from "@/components/farm-workspace";
import { LiveHistory } from "@/features/history/components/live-history";
import type { CreateActionRequest } from "@/features/farm-control/types";
import { initialFarms } from "@/lib/demo-data";

beforeEach(() => vi.stubGlobal("WebSocket", undefined));
afterEach(() => vi.unstubAllGlobals());

it("starts a real farm session from the workspace and sends all three actions to it", async () => {
  const farmId = "c1d83f9f-f078-4c42-b514-445ea19802b6";
  const simulationId = "5d04a714-d2f3-4989-b414-a6eafb7bb240";
  const timestamp = "2026-10-24T12:00:00Z";
  const farm = {
    id: farmId,
    name: "Farm live",
    area_m2: 100,
    weather: "sunny",
    soil: { type: "loam", initial_moisture_percent: 30 },
    simulation: { speed_multiplier: 60, random_seed: 42 },
  };
  const requests: CreateActionRequest[] = [];
  let started = false;
  const fetcher = vi.fn(async (url: string, options?: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/api/farms") return Response.json({ items: [farm], total: 1 });
    if (path === `/api/farms/${farmId}/simulations`) {
      if (options?.method === "POST") {
        started = true;
        return Response.json({ simulation_id: simulationId, status: "READY" }, { status: 202 });
      }
      return Response.json({
        items: started ? [{ simulation_id: simulationId, status: "RUNNING", created_at: timestamp }] : [],
        total: Number(started),
      });
    }
    if (path === `/api/simulations/${simulationId}`) {
      return Response.json({
        simulation_id: simulationId, farm_id: farmId, worker_id: "worker_01",
        status: "RUNNING", farm_config: farm, pending_command_id: null,
        last_lifecycle_sequence: 1, latest_telemetry: null,
      });
    }
    if (path === `/api/simulations/${simulationId}/actions`) {
      if (options?.method === "POST") {
        const request = JSON.parse(String(options.body)) as CreateActionRequest;
        requests.push(request);
        return Response.json({
          ...request, simulation_id: simulationId, status: "applied",
          created_at: timestamp, finished_at: timestamp,
        });
      }
      return Response.json({ items: [], total: 0 });
    }
    throw new Error(`Unexpected request ${path}`);
  });
  vi.stubGlobal("fetch", fetcher);
  render(<FarmWorkspace demo={false} />);
  fireEvent.click(await screen.findByRole("button", { name: farm.name }));
  const start = screen.getByRole<HTMLButtonElement>("button", { name: "Tạo và bắt đầu phiên" });
  await waitFor(() => expect(start.disabled).toBe(false));
  fireEvent.click(start);
  fireEvent.click(await screen.findByRole("button", { name: "Tưới nước" }));
  const log = within(
    screen.getByRole("region", { name: "Trạng thái lệnh điều khiển" }),
  );
  await log.findByText("Tưới 50 L");
  fireEvent.click(screen.getByRole("button", { name: "Bón phân" }));
  await log.findByText("Bón 5 kg (16-16-8)");
  const rain = screen.getByRole<HTMLButtonElement>("button", { name: /^Mưa lớn/ });
  await waitFor(() => expect(rain.disabled).toBe(false));
  fireEvent.click(rain);
  await waitFor(() => expect(rain.getAttribute("aria-pressed")).toBe("true"));
  expect(requests.map((item) => item.type)).toEqual(["IRRIGATE", "FERTILIZE", "CHANGE_WEATHER"]);
  expect(new Set(requests.map((item) => item.command_id)).size).toBe(3);
});

it("opens the current session of the farm clicked in the list", async () => {
  const farm = {
    id: "c1d83f9f-f078-4c42-b514-445ea19802b6",
    name: "Vườn rau",
    area_m2: 100,
    weather: "sunny",
    soil: { type: "loam", initial_moisture_percent: 30 },
    simulation: { speed_multiplier: 60, random_seed: 42 },
    open_run: { status: "RUNNING", worker_id: "worker_01", has_pending_command: false },
  };
  const other = {
    ...farm, id: "farm-a", name: "Farm A",
    open_run: { status: "READY", worker_id: "worker_02", has_pending_command: true },
  };
  const open = "5d04a714-d2f3-4989-b414-a6eafb7bb240";
  const date = "2026-10-24T18:30:00Z";
  const fetcher = vi.fn(async (url: string) => {
    switch (new URL(url).pathname) {
      case "/api/farms":
        return Response.json({ items: [other, farm], total: 2 });
      case `/api/farms/${farm.id}/simulations`:
        return Response.json({ items: [
          { simulation_id: "stopped-run", status: "STOPPED", created_at: date },
          { simulation_id: open, status: "RUNNING", created_at: date },
        ], total: 2 });
      case `/api/simulations/${open}`:
        return Response.json({
          simulation_id: open, farm_id: farm.id, farm_config: farm,
          status: "RUNNING", worker_id: "worker_01", initial_simulated_time: date,
        });
      case `/api/simulations/${open}/actions`:
        return Response.json({ items: [], total: 0 });
      default:
        throw new Error(`Unexpected request ${url}`);
    }
  });
  vi.stubGlobal("fetch", fetcher);
  render(<FarmWorkspace demo={false} />);

  const farmButton = await screen.findByRole("button", { name: farm.name });
  const farmCard = within(farmButton.closest("article")!);
  expect(farmCard.getByText("Đang chạy")).toBeDefined();
  expect(farmCard.getByText("worker_01")).toBeDefined();
  expect(farmCard.getByRole<HTMLButtonElement>("button", { name: "Chỉnh sửa Vườn rau" }).disabled).toBe(true);
  expect(screen.getByText("Đang chờ lệnh")).toBeDefined();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Chỉnh sửa Farm A" }).disabled).toBe(true);
  fireEvent.click(farmButton);
  const session = await screen.findByRole("region", { name: "Phiên mô phỏng" });
  expect(screen.getByLabelText<HTMLSelectElement>("Chọn nông trại").value).toBe(farm.id);
  expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Phiên mô phỏng" }).value).toBe(open);
  expect(within(session).getByText("Đang chạy")).toBeDefined();
  expect(within(session).getByText(/01:30:00.*25\/10\/2026/)).toBeDefined();
  expect(within(session).getByText("UTC+7")).toBeDefined();
  expect(within(session).getByRole("button", { name: "Tạm dừng" })).toBeDefined();
  expect(fetcher.mock.calls.some(([url]) => url.includes(other.id + "/simulations"))).toBe(false);
});

it("shows system summary and all live farms in the Overview tab", async () => {
  const farmA = {
    id: "farm-1",
    name: "Vườn số 1",
    area_m2: 100,
    weather: "sunny",
    soil: { type: "loam", initial_moisture_percent: 32 },
    simulation: { speed_multiplier: 60, random_seed: 1 },
    open_run: { status: "RUNNING", worker_id: "worker_01", has_pending_command: false },
  };
  const farmB = {
    id: "farm-2",
    name: "Vườn số 2",
    area_m2: 250,
    weather: "rainy",
    soil: { type: "clay", initial_moisture_percent: 40 },
    simulation: { speed_multiplier: 360, random_seed: 2 },
    open_run: { status: "RUNNING", worker_id: "worker_02", has_pending_command: false },
  };
  const runB = "run-b-id";
  const date = "2026-10-24T12:00:00Z";
  const fetcher = vi.fn(async (url: string) => {
    switch (new URL(url).pathname) {
      case "/api/farms":
        return Response.json({ items: [farmA, farmB], total: 2 });
      case `/api/farms/${farmB.id}/simulations`:
        return Response.json({
          items: [{ simulation_id: runB, status: "RUNNING", created_at: date }],
          total: 1,
        });
      case `/api/simulations/${runB}`:
        return Response.json({
          simulation_id: runB,
          farm_id: farmB.id,
          farm_config: farmB,
          status: "RUNNING",
          worker_id: "worker_02",
          initial_simulated_time: date,
        });
      case `/api/simulations/${runB}/actions`:
        return Response.json({ items: [], total: 0 });
      default:
        throw new Error(`Unexpected request ${url}`);
    }
  });
  vi.stubGlobal("fetch", fetcher);
  render(<FarmWorkspace demo={false} />);
  await screen.findByRole("button", { name: farmA.name });

  fireEvent.click(screen.getByRole("button", { name: /^Tổng quan/ }));

  const summary = within(screen.getByRole("region", { name: "Tổng quan hệ thống" }));
  expect(summary.getByText("Tổng nông trại")).toBeDefined();
  expect(summary.getByText("Phiên đang chạy")).toBeDefined();
  expect(summary.getByText("350")).toBeDefined();

  const overviewList = within(screen.getByRole("region", { name: "Danh sách nông trại" }));
  expect(overviewList.getByRole("heading", { name: farmA.name })).toBeDefined();
  expect(overviewList.getByRole("heading", { name: farmB.name })).toBeDefined();
  expect(overviewList.getByText("worker_01")).toBeDefined();
  expect(overviewList.getByText("worker_02")).toBeDefined();

  const farmBCard = within(
    overviewList.getByRole("heading", { name: farmB.name }).closest("article")!,
  );
  expect(farmBCard.getByRole<HTMLButtonElement>("button", { name: "Sửa" }).disabled).toBe(true);
  fireEvent.click(farmBCard.getByRole("button", { name: "Điều khiển" }));
  await screen.findByRole("region", { name: "Phiên mô phỏng" });
  expect(screen.getByLabelText<HTMLSelectElement>("Chọn nông trại").value).toBe(farmB.id);
});

it("creates a farm through the API and loads it again after remounting", async () => {
  let rows: unknown[] = [];
  const fetcher = vi.fn(async (_url: string, options: RequestInit) => {
    if (options.method === "POST") {
      const row = { ...JSON.parse(String(options.body)), id: "saved-farm" };
      rows = [row];
      return Response.json(row, { status: 201 });
    }
    return Response.json({ items: rows, total: rows.length });
  });
  vi.stubGlobal("fetch", fetcher);

  const first = render(<FarmWorkspace demo={false} />);
  const create = screen.getByRole("button", {
    name: "Tạo nông trại",
  }) as HTMLButtonElement;
  await waitFor(() => expect(create.disabled).toBe(false));
  fireEvent.click(create);
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByLabelText("Tên nông trại"), {
    target: { value: "Farm DB" },
  });
  fireEvent.change(dialog.getByLabelText("Diện tích (m²)"), {
    target: { value: "0.25" },
  });
  fireEvent.click(dialog.getByRole("button", { name: "Tạo nông trại" }));
  await screen.findByRole("heading", { name: "Farm DB" });
  expect(
    fetcher.mock.calls.some(([, options]) => options.method === "POST"),
  ).toBe(true);
  const submission = fetcher.mock.calls.find(
    ([, options]) => options.method === "POST",
  );
  expect(JSON.parse(String(submission?.[1].body)).area_m2).toBe(0.25);
  first.unmount();

  render(<FarmWorkspace demo={false} />);
  await screen.findByRole("heading", { name: "Farm DB" });
});

it("only patches edited fields and preserves a large existing seed", async () => {
  const row = {
    id: "saved-farm",
    name: "Farm DB",
    area_m2: 0.25,
    weather: "sunny",
    soil: { type: "loam", initial_moisture_percent: 30.125 },
    simulation: { speed_multiplier: 60, random_seed: 9007199254740992 },
  };
  const fetcher = vi.fn(async (_url: string, options: RequestInit) => {
    if (options.method === "PATCH") {
      return Response.json({ ...row, ...JSON.parse(String(options.body)) });
    }
    return Response.json({ items: [row], total: 1 });
  });
  vi.stubGlobal("fetch", fetcher);
  render(<FarmWorkspace demo={false} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Chỉnh sửa Farm DB" }),
  );
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByLabelText("Tên nông trại"), {
    target: { value: "Farm mới" },
  });
  fireEvent.click(dialog.getByRole("button", { name: "Lưu thay đổi" }));
  await screen.findByRole("heading", { name: "Farm mới" });
  const request = fetcher.mock.calls.find(
    ([, options]) => options.method === "PATCH",
  );
  expect(JSON.parse(String(request?.[1].body))).toEqual({ name: "Farm mới" });
});

it("retries history loading and sends the history time filter to the API", async () => {
  let failHistory = true;
  const fetcher = vi.fn(async (url: string) => {
    if (url.includes("/farms/")) {
      return Response.json({
        items: [
          {
            id: "run-a",
            created_at: "2026-10-24T12:00:00Z",
            status: "STOPPED",
          },
        ],
        total: 1,
      });
    }
    if (failHistory) {
      failHistory = false;
      return Response.json({}, { status: 503 });
    }
    return Response.json({
      simulation_id: "run-a",
      sensor_readings: [
        {
          event_id: "reading-a",
          sequence: 1,
          simulated_time: "2026-10-24T18:30:00Z",
          received_at: "2026-10-24T05:30:00Z",
          sensors: {},
        },
      ],
      commands: [
        {
          command_id: "command-a",
          type: "IRRIGATE",
          status: "applied",
          created_at: "2026-10-24T13:00:00Z",
        },
      ],
    });
  });
  vi.stubGlobal("fetch", fetcher);
  render(<LiveHistory farms={initialFarms} selectedId={initialFarms[0].id} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Thử lại lịch sử" }),
  );
  await screen.findByText("IRRIGATE");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText(/01:30:00.*25\/10\/2026/)).toBeDefined();
  expect(screen.getByText(/20:00:00.*24\/10\/2026/)).toBeDefined();
  fireEvent.change(screen.getByLabelText("Từ (giờ nhận dữ liệu, UTC+7)"), {
    target: { value: "2026-10-24T02:00" },
  });
  fireEvent.change(screen.getByLabelText("Đến (UTC+7)"), {
    target: { value: "2026-10-24T12:00" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Lọc" }));
  await waitFor(() =>
    expect(
      fetcher.mock.calls.some(([url]) => {
        const { pathname, searchParams } = new URL(url);
        return (
          pathname.endsWith("/run-a/history") &&
          searchParams.get("from") === "2026-10-23T19:00:00.000Z" &&
          searchParams.get("to") === "2026-10-24T05:00:00.000Z"
        );
      }),
    ).toBe(true),
  );
});
