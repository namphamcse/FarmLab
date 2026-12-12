import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ControlPanel } from "@/features/farm-control/components/control-panel";
import {
  ActionClientError,
  type ActionTransport,
} from "@/features/farm-control/api";
import type {
  ActionCommandRecord,
  CreateActionRequest,
} from "@/features/farm-control/types";
import { initialFarms } from "@/lib/demo-data";

describe("ControlPanel API mode (F2)", () => {
  it("submits action as queued, waits for applied status, and preserves command_id on retry", async () => {
    const onAction = vi.fn();
    const submittedIds: string[] = [];
    let attempt = 0;

    const recordFor = (
      commandId: string,
      status: ActionCommandRecord["status"],
    ): ActionCommandRecord => ({
      command_id: commandId,
      simulation_id: "sim-123",
      type: "IRRIGATE",
      payload: { water_liters: 50 },
      status,
      created_at: "2026-10-24T12:00:00Z",
      finished_at:
        status === "applied" || status === "failed"
          ? "2026-10-24T12:00:01Z"
          : null,
      failure_source: null,
      error_code: null,
      error_message: null,
    });

    const transport: ActionTransport = {
      listActions: vi.fn(async () => ({
        items:
          attempt >= 2 && submittedIds[0]
            ? [recordFor(submittedIds[0], "applied")]
            : [],
        total: attempt >= 2 ? 1 : 0,
        limit: 50,
        offset: 0,
      })),
      submitAction: vi.fn(async (_simId, req) => {
        attempt += 1;
        submittedIds.push(req.command_id);
        if (attempt === 1) {
          throw new ActionClientError("Broker unavailable", {
            status: 503,
            code: "BROKER_UNAVAILABLE",
          });
        }
        return recordFor(req.command_id, "queued");
      }),
    };

    render(
      <ControlPanel
        farm={initialFarms[0]}
        onAction={onAction}
        simulationId="sim-123"
        transport={transport}
        pollIntervalMs={50}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Tưới nước" }));

    // First attempt fails with 503; retry button appears and onAction is NOT called prematurely.
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Thử lại" })).toBeDefined();
    });
    const toast = within(screen.getByRole("status"));
    const log = within(
      screen.getByRole("region", { name: "Trạng thái lệnh điều khiển" }),
    );
    expect(toast.getByText("Tưới 50 L")).toBeDefined();
    expect(toast.getByText("Thất bại")).toBeDefined();
    expect(onAction).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));

    await waitFor(() => {
      expect(log.getByText("Đang chờ Worker")).toBeDefined();
    });
    expect(submittedIds).toHaveLength(2);
    expect(submittedIds[0]).toBe(submittedIds[1]);
    expect(onAction).not.toHaveBeenCalled();

    // Poll updates command from queued -> applied.
    await waitFor(() => {
      expect(log.getByText("Đã áp dụng")).toBeDefined();
    });
    expect(toast.getByText("Đã áp dụng")).toBeDefined();
  });

  it.each(["applied", "failed"] as const)(
    "selects weather immediately and preserves the Worker result (%s) when the POST responds late",
    async (outcome) => {
      const simulationId = "sim-123";
      const date = "2026-10-24T12:00:00Z";
      let request: CreateActionRequest;
      let respond: (record: ActionCommandRecord) => void = () => {};
      let records: ActionCommandRecord[] = [];
      const transport: ActionTransport = {
        listActions: vi.fn(async () => ({
          items: records,
          total: records.length,
          limit: 100,
          offset: 0,
        })),
        submitAction: vi.fn(async (_simulationId, action) => {
          request = action;
          return new Promise<ActionCommandRecord>((resolve) => {
            respond = resolve;
          });
        }),
      };
      const props = {
        farm: initialFarms[0],
        simulationId,
        transport,
        pollIntervalMs: 0,
      };
      const view = render(<ControlPanel {...props} />);
      const weatherPanel = screen
        .getByRole("heading", { name: "Kịch bản thời tiết" })
        .closest("section");
      expect(weatherPanel?.dataset.weather).toBe("sunny");
      const clouds = screen.getByRole("button", { name: "Nhiều mây" });
      fireEvent.click(clouds);
      expect(clouds.getAttribute("aria-pressed")).toBe("true");
      expect(weatherPanel?.dataset.weather).toBe("cloudy");
      const toast = within(screen.getByRole("status"));
      expect(toast.getByText("Thời tiết: Nhiều mây")).toBeDefined();
      expect(toast.getByText("Đang gửi")).toBeDefined();

      const response: ActionCommandRecord = {
        ...request!,
        payload: { ...request!.payload },
        simulation_id: simulationId,
        status: "queued",
        created_at: date,
        finished_at: null,
        failure_source: null,
        error_code: null,
        error_message: null,
      };
      const failed = outcome === "failed";
      records = [
        {
          ...response,
          status: outcome,
          finished_at: date,
          failure_source: failed ? "worker" : null,
          error_message: failed ? "Worker rejected this command" : null,
        },
      ];
      view.rerender(<ControlPanel {...props} actionEventId="worker-result" />);
      await waitFor(() =>
        expect(screen.getByRole("status").textContent).toContain(
          failed ? "Thất bại" : "Đã áp dụng",
        ),
      );
      await act(async () => respond(response));

      expect(clouds.getAttribute("aria-pressed")).toBe(
        failed ? "false" : "true",
      );
      expect(weatherPanel?.dataset.weather).toBe(failed ? "sunny" : "cloudy");
      expect(screen.getByRole("status").textContent).toContain(
        failed ? "Thất bại" : "Đã áp dụng",
      );
    },
  );

  it("blocks custom NPK ratios whose sum exceeds 100%", async () => {
    const submitAction = vi.fn();
    const transport: ActionTransport = {
      listActions: vi.fn(async () => ({
        items: [],
        total: 0,
        limit: 50,
        offset: 0,
      })),
      submitAction,
    };

    render(
      <ControlPanel
        farm={initialFarms[0]}
        onAction={vi.fn()}
        simulationId="sim-123"
        transport={transport}
        pollIntervalMs={0}
      />,
    );

    fireEvent.change(screen.getByLabelText("Tỷ lệ N–P–K"), {
      target: { value: "custom" },
    });
    fireEvent.change(screen.getByLabelText("N (%)"), {
      target: { value: "50" },
    });
    fireEvent.change(screen.getByLabelText("P₂O₅ (%)"), {
      target: { value: "30" },
    });
    fireEvent.change(screen.getByLabelText("K₂O (%)"), {
      target: { value: "25" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Bón phân" }));

    expect(screen.getByRole("alert").textContent).toContain("100%");
    expect(submitAction).not.toHaveBeenCalled();
  });

  it("blocks 0-0-0 custom NPK ratio, skips redundant weather selection, and cleans up failed soil tracking", async () => {
    const submitAction = vi.fn(async () => {
      throw new ActionClientError("Worker is offline", {
        status: 503,
        code: "WORKER_OFFLINE",
      });
    });
    const onSoilActionSubmitted = vi.fn();
    const onSoilActionFailed = vi.fn();
    const transport: ActionTransport = {
      listActions: vi.fn(async () => ({
        items: [],
        total: 0,
        limit: 50,
        offset: 0,
      })),
      submitAction,
    };

    render(
      <ControlPanel
        farm={initialFarms[0]}
        simulationId="sim-123"
        transport={transport}
        pollIntervalMs={0}
        onSoilActionSubmitted={onSoilActionSubmitted}
        onSoilActionFailed={onSoilActionFailed}
      />,
    );

    // C-06: clicking the already-active weather preset does not dispatch a redundant command.
    fireEvent.click(screen.getByRole("button", { name: "Ngày nắng" }));
    expect(submitAction).not.toHaveBeenCalled();

    // C-05: 0-0-0 custom fertilizer is rejected client-side.
    fireEvent.change(screen.getByLabelText("Tỷ lệ N–P–K"), {
      target: { value: "custom" },
    });
    fireEvent.change(screen.getByLabelText("N (%)"), {
      target: { value: "0" },
    });
    fireEvent.change(screen.getByLabelText("P₂O₅ (%)"), {
      target: { value: "0" },
    });
    fireEvent.change(screen.getByLabelText("K₂O (%)"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Bón phân" }));
    expect(screen.getByRole("alert").textContent).toContain("lớn hơn 0%");
    expect(submitAction).not.toHaveBeenCalled();

    // C-03 & C-04: rejected irrigation cleans up tracking and does not show Retry on WORKER_OFFLINE.
    fireEvent.click(screen.getByRole("button", { name: "Tưới nước" }));
    await waitFor(() => {
      expect(onSoilActionFailed).toHaveBeenCalledTimes(1);
    });
    expect(onSoilActionSubmitted).toHaveBeenCalledTimes(1);
    expect(onSoilActionFailed).toHaveBeenCalledWith(
      onSoilActionSubmitted.mock.calls[0][0],
    );
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
  });
});
