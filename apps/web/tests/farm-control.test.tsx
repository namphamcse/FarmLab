import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ControlPanel } from "@/features/farm-control/components/control-panel";
import { ActionClientError, type ActionTransport } from "@/features/farm-control/api";
import type { ActionCommandRecord } from "@/features/farm-control/types";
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
      finished_at: status === "applied" || status === "failed" ? "2026-10-24T12:00:01Z" : null,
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
    expect(onAction).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));

    await waitFor(() => {
      expect(screen.getByText("Đang chờ Worker")).toBeDefined();
    });
    expect(submittedIds).toHaveLength(2);
    expect(submittedIds[0]).toBe(submittedIds[1]);
    expect(onAction).not.toHaveBeenCalled();

    // Poll updates command from queued -> applied.
    await waitFor(() => {
      expect(screen.getByText("Đã áp dụng")).toBeDefined();
    });
  });

  it("blocks custom NPK ratios whose sum exceeds 100%", async () => {
    const submitAction = vi.fn();
    const transport: ActionTransport = {
      listActions: vi.fn(async () => ({ items: [], total: 0, limit: 50, offset: 0 })),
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
    fireEvent.change(screen.getByLabelText("N (%)"), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("P₂O₅ (%)"), { target: { value: "30" } });
    fireEvent.change(screen.getByLabelText("K₂O (%)"), { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: "Bón phân" }));

    expect(screen.getByRole("alert").textContent).toContain("100%");
    expect(submitAction).not.toHaveBeenCalled();
  });
});
