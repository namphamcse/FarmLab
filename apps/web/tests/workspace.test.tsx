import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FarmWorkspace } from "@/components/farm-workspace";
import { FarmForm } from "@/features/farm-setup/components/farm-form";
import { ControlPanel } from "@/features/farm-control/components/control-panel";
import { HistoryView } from "@/features/simulations/components/history-view";
import { initialFarms } from "@/lib/demo-data";

// Test workspace behavior separately from Recharts' browser layout machinery.
vi.mock("@/features/simulations/components/sensor-chart", () => ({
  SensorChart: () => <section aria-label="Chart fixture" />,
}));

function nav(name: string) {
  fireEvent.click(
    within(
      screen.getByRole("navigation", { name: "Điều hướng chính" }),
    ).getByRole("button", {
      name: name.startsWith("Nông trại") ? /^Nông trại/ : name,
    }),
  );
}
function selectFarm(value: string) {
  fireEvent.change(screen.getByRole("combobox", { name: "Chọn nông trại" }), {
    target: { value },
  });
}
function field(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}

describe("workspace demo flows", () => {
  it("navigates all five screens without requiring a backend", () => {
    render(<FarmWorkspace />);
    for (const name of [
      "Điều khiển",
      "Lịch sử mô phỏng",
      "Hệ thống Workers",
      "Nông trại",
      "Tổng quan",
    ]) {
      nav(name === "Nông trại" ? "Nông trại 3" : name);
      expect(screen.getByRole("heading", { level: 1, name })).toBeDefined();
    }
  });

  it("creates a farm, selects it, and enables controls only after Start", () => {
    render(<FarmWorkspace />);
    fireEvent.click(screen.getByRole("button", { name: "Tạo nông trại" }));
    field("Tên nông trại", "Farm kiểm thử");
    field("Diện tích (m²)", "250");
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Tạo nông trại",
      }),
    );
    expect(
      screen.getByRole("heading", { name: "Farm kiểm thử" }),
    ).toBeDefined();
    nav("Điều khiển");
    expect(
      (
        screen.getByRole("button", {
          name: "Tưới nước",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(
      (
        screen.getByRole("combobox", {
          name: "Chọn nông trại",
        }) as HTMLSelectElement
      ).selectedOptions[0].text,
    ).toBe("Farm kiểm thử");
    fireEvent.click(screen.getByRole("button", { name: "Bắt đầu" }));
    expect(
      (
        screen.getByRole("button", {
          name: "Tưới nước",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
  });

  it("locks actions when paused and keeps sample sensors unchanged after irrigation", () => {
    render(<FarmWorkspace />);
    fireEvent.click(screen.getByRole("button", { name: "Tạm dừng" }));
    expect(
      (screen.getByRole("button", { name: "Tưới 50 L" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Tiếp tục" }));
    fireEvent.click(screen.getByRole("button", { name: "Tưới 50 L" }));
    expect(screen.getByText("50 lít · Demo")).toBeDefined();
    expect(screen.getByText("42.8")).toBeDefined();
  });

  it("isolates weather/actions per farm and Reset restores the saved weather", () => {
    render(<FarmWorkspace />);
    nav("Điều khiển");
    fireEvent.click(screen.getByRole("button", { name: /Giông bão/ }));
    expect(screen.getByText("Giông bão · Demo")).toBeDefined();
    selectFarm("farm-02");
    expect(screen.queryByText("Giông bão · Demo")).toBeNull();
    expect(
      screen
        .getByRole("button", { name: /Nhiều mây/ })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    selectFarm("farm-01");
    fireEvent.click(screen.getByRole("button", { name: "Đặt lại mô phỏng" }));
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Đặt lại phiên",
      }),
    );
    expect(
      screen
        .getByRole("button", { name: /Ngày nắng/ })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    nav("Hệ thống Workers");
    expect(screen.queryByText("Vườn ban mai")).toBeNull();
    expect(screen.getByText("Cánh đồng xanh")).toBeDefined();
  });

  it("prevents editing active farms, then permits edits after Stop", () => {
    render(<FarmWorkspace />);
    nav("Nông trại 3");
    expect(
      (
        screen.getByRole("button", {
          name: "Chỉnh sửa Vườn ban mai",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    nav("Điều khiển");
    fireEvent.click(screen.getByRole("button", { name: "Dừng mô phỏng" }));
    nav("Nông trại 3");
    fireEvent.click(
      screen.getByRole("button", { name: "Chỉnh sửa Vườn ban mai" }),
    );
    field("Tên nông trại", "Vườn đã sửa");
    fireEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    expect(screen.getByRole("heading", { name: "Vườn đã sửa" })).toBeDefined();
  });

  it("keeps a repeated action notification visible for a fresh timeout", () => {
    vi.useFakeTimers();
    render(<FarmWorkspace />);
    fireEvent.click(screen.getByRole("button", { name: "Tưới 50 L" }));
    act(() => vi.advanceTimersByTime(4000));
    fireEvent.click(screen.getByRole("button", { name: "Tưới 50 L" }));
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByRole("status").textContent).toContain("tưới nước");
  });

  it("opens the mobile drawer, traps keyboard focus and restores focus on Escape", () => {
    render(<FarmWorkspace />);
    const opener = screen.getByRole("button", { name: "Mở menu" });
    opener.focus();
    fireEvent.click(opener);
    const first = screen.getByRole("button", {
      name: "Virtual Farm Lab — Tổng quan",
    });
    const last = screen.getByRole("button", { name: /Tìm hiểu bản demo/ });
    expect(document.activeElement).toBe(first);
    expect(document.body.style.overflow).toBe("hidden");
    fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
    fireEvent.keyDown(last, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    fireEvent.keyDown(first, { key: "Escape" });
    expect(document.activeElement).toBe(opener);
    expect(opener.getAttribute("aria-expanded")).toBe("false");
    expect(document.body.style.overflow).toBe("");
  });
});

describe("forms and history", () => {
  it("rejects whitespace-only farm names", () => {
    const save = vi.fn();
    render(<FarmForm onClose={vi.fn()} onSave={save} />);
    field("Tên nông trại", "   ");
    fireEvent.click(screen.getByRole("button", { name: "Tạo nông trại" }));
    expect(save).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("tên nông trại");
  });

  it("allows clearing the irrigation field before typing a replacement", () => {
    render(<ControlPanel farm={initialFarms[0]} onAction={vi.fn()} />);
    const input = screen.getByRole("spinbutton", {
      name: /Lượng nước/,
    }) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "" } });
    expect(input.value).toBe("");
  });

  it("does not dispatch an invalid zero-water action", () => {
    const action = vi.fn();
    render(<ControlPanel farm={initialFarms[0]} onAction={action} />);
    fireEvent.change(screen.getByRole("spinbutton", { name: /Lượng nước/ }), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Tưới nước" }));
    expect(action).not.toHaveBeenCalled();
  });

  it("combines history filters, handles empty results, and resets filters", () => {
    render(<HistoryView />);
    field("Tìm lịch sử", "Vườn ban mai");
    expect(screen.getAllByRole("row")).toHaveLength(3);
    field("Lọc trạng thái phiên", "Đã dừng");
    expect(
      screen.getByRole("heading", { name: "Không tìm thấy phiên" }),
    ).toBeDefined();
    expect(
      (
        screen.getByRole("button", {
          name: "Xuất CSV mẫu",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Xóa bộ lọc" }));
    expect(screen.getAllByRole("row")).toHaveLength(6);
  });

  it("exports only the filtered rows in a valid downloadable CSV", async () => {
    const create = vi.fn((_blob: Blob) => "blob:history-demo");
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: create,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    render(<HistoryView />);
    field("Tìm lịch sử", "SIM-022");
    fireEvent.click(screen.getByRole("button", { name: "Xuất CSV mẫu" }));
    expect(click).toHaveBeenCalledOnce();
    const blob = create.mock.calls[0][0] as Blob;
    const csv = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(blob);
    });
    expect(csv).toContain('"SIM-022"');
    expect(csv).not.toContain("SIM-024");
    expect(csv.split("\r\n")).toHaveLength(2);
  });
});
