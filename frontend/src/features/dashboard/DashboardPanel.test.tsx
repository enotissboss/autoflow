import { screen } from "@testing-library/react";
import { vi } from "vitest";
import type { Dashboard } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { DashboardPanel } from "./DashboardPanel";

let data: Dashboard | undefined;
vi.mock("../../api/queries/automations", () => ({ useDashboard: () => ({ data }) }));

const day = (d: string, success: number, failed: number) => ({ day: d, success, failed });

describe("DashboardPanel", () => {
  it("пустое пространство — ничего", () => {
    data = {
      days: [],
      runs_total: 0,
      runs_failed: 0,
      ai_requests: 0,
      ai_cost: 0,
      automations_total: 0,
      automations_active: 0,
      attention: [],
    };
    renderWithProviders(<DashboardPanel />);
    expect(screen.queryByText("Запуски за 7 дней")).not.toBeInTheDocument();
  });

  it("цифры недели и «требуют внимания» со ссылкой", () => {
    data = {
      days: [day("2026-10-23", 3, 1), day("2026-10-24", 5, 0)],
      runs_total: 9,
      runs_failed: 1,
      ai_requests: 12,
      ai_cost: 0.0421,
      automations_total: 4,
      automations_active: 2,
      attention: [
        {
          automation_id: "a1",
          name: "Заявки",
          reason: "trigger_error",
          detail: "Триггер не работает: бот удалён",
        },
      ],
    };
    renderWithProviders(<DashboardPanel />);
    expect(screen.getByText("9")).toBeInTheDocument();
    expect(screen.getByText("с ошибкой: 1")).toBeInTheDocument();
    expect(screen.getByText("$0,04")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Заявки" })).toHaveAttribute("href", "/automations/a1");
  });
});
