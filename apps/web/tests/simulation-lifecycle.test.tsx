import { act, renderHook, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useSimulation } from "@/features/simulations/hooks/use-simulation";
import type {
  RealtimeEnvelope,
  SimulationCommandAccepted,
} from "@/features/simulations/types";

const mocks = vi.hoisted(() => ({
  getSimulation: vi.fn(),
  pauseSimulation: vi.fn(),
  onEvent: null as ((event: RealtimeEnvelope) => void) | null,
}));

vi.mock("@/features/simulations/api", () => ({
  getSimulation: mocks.getSimulation,
  pauseSimulation: mocks.pauseSimulation,
}));

vi.mock("@/features/simulations/hooks/use-simulation-stream", () => ({
  useSimulationStream: ({
    onEvent,
  }: {
    onEvent: (event: RealtimeEnvelope) => void;
  }) => {
    mocks.onEvent = onEvent;
    return { connectionState: "connected", wsError: null };
  },
}));

it.each(["PAUSED", "FAILED"] as const)(
  "keeps the Worker outcome %s when HTTP 202 arrives later",
  async (outcome) => {
    const simulationId = "c1d83f9f-f078-4c42-b514-445ea19802b6";
    const commandId = "5d04a714-d2f3-4989-b414-a6eafb7bb240";
    const running = {
      simulation_id: simulationId,
      farm_id: "farm-a",
      worker_id: "worker_01",
      status: "RUNNING",
      last_lifecycle_sequence: 1,
      pending_command_id: null,
    } as const;
    mocks.getSimulation.mockResolvedValue(running);
    let respond: (response: SimulationCommandAccepted) => void = () => {};
    mocks.pauseSimulation.mockReturnValue(
      new Promise<SimulationCommandAccepted>((resolve) => {
        respond = resolve;
      }),
    );
    const { result } = renderHook(() => useSimulation(simulationId));
    await waitFor(() =>
      expect(result.current.simulation?.status).toBe("RUNNING"),
    );
    let pending: Promise<void> | undefined;
    act(() => {
      pending = result.current.pause(commandId);
    });
    const failed = outcome === "FAILED";
    act(() => {
      mocks.onEvent?.({
        simulation_id: simulationId,
        event_id: "outcome",
        kind: "event",
        routing_key: "event.test",
        data: {
          sequence: 2,
          type: failed ? "COMMAND_FAILED" : "SIMULATION_STATUS_CHANGED",
          payload: failed
            ? {
                command_id: commandId,
                code: "INVALID_STATE",
                message: "Worker refused",
              }
            : { command_id: commandId, status: "PAUSED" },
        },
      });
    });
    await act(async () => {
      respond({
        ...running,
        command_id: commandId,
        command_status: "queued",
        pending_command_id: commandId,
        stop_reason: null,
      });
      await pending;
    });
    expect(result.current.simulation?.status).toBe(
      failed ? "RUNNING" : "PAUSED",
    );
    expect(result.current.simulation?.pending_command_id).toBeNull();
    expect(result.current.error).toBe(
      failed ? "INVALID_STATE: Worker refused" : null,
    );
  },
);
