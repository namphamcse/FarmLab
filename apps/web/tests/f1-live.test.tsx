import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FarmWorkspace } from "@/components/farm-workspace";
import { LiveHistory } from "@/features/history/components/live-history";
import { initialFarms } from "@/lib/demo-data";

afterEach(() => vi.unstubAllGlobals());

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
      sensor_readings: [],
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
  fireEvent.change(screen.getByLabelText("Từ (giờ nhận dữ liệu)"), {
    target: { value: "2026-10-24T12:00" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Lọc" }));
  await waitFor(() =>
    expect(
      fetcher.mock.calls.some(
        ([url]) =>
          url.includes("/run-a/history?") &&
          new URL(url).searchParams.has("from"),
      ),
    ).toBe(true),
  );
});
