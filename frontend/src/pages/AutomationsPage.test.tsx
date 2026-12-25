import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/errors";
import type { AutomationPage } from "../api/types";
import { queryResult, renderWithProviders } from "../test/render";
import { AutomationsPage } from "./AutomationsPage";

let listState: ReturnType<typeof queryResult<AutomationPage>>;

vi.mock("../api/queries/automations", () => ({
  useAutomations: () => listState,
  useCreateAutomation: () => ({ mutate: vi.fn(), reset: vi.fn(), error: null, isPending: false }),
  useDeleteAutomation: () => ({ mutate: vi.fn(), isPending: false }),
  useSetAutomationActive: () => ({ mutate: vi.fn(), isPending: false }),
  useUpdateAutomation: () => ({ mutate: vi.fn(), reset: vi.fn(), error: null, isPending: false }),
  useCopyAutomation: () => ({ mutate: vi.fn(), isPending: false }),
  useMoveAutomation: () => ({ mutate: vi.fn(), isPending: false }),
  useAutomation: () => ({ data: undefined }),
  useDashboard: () => ({ data: undefined }),
}));

// Чек-лист новичка тянет свои запросы — здесь проверяем только список.
vi.mock("../features/onboarding/OnboardingChecklist", () => ({ OnboardingChecklist: () => null }));
vi.mock("../features/scenarios/ScenarioModal", () => ({ ScenarioModal: () => null }));

const page = (items: AutomationPage["items"]): AutomationPage => ({
  items,
  total: items.length,
  limit: 20,
  offset: 0,
});

describe("AutomationsPage: состояния", () => {
  it("загрузка", () => {
    listState = queryResult<AutomationPage>({ isPending: true });
    renderWithProviders(<AutomationsPage />);
    expect(screen.getByTestId("loader")).toBeInTheDocument();
  });

  it("пусто", () => {
    listState = queryResult({ data: page([]) });
    renderWithProviders(<AutomationsPage />);
    expect(screen.getByText("Автоматизаций пока нет")).toBeInTheDocument();
  });

  it("ошибка с кодом запроса", () => {
    listState = queryResult<AutomationPage>({
      error: new ApiError(500, { code: "internal_error", message: "x", request_id: "req-1" }),
    });
    renderWithProviders(<AutomationsPage />);
    expect(screen.getByRole("alert")).toHaveTextContent("Что-то пошло не так. Код: req-1");
    expect(screen.getByRole("button", { name: "Повторить" })).toBeInTheDocument();
  });

  it("данные", () => {
    listState = queryResult({
      data: page([
        {
          id: "a1",
          name: "Заявки из чата",
          description: "",
          group_id: null,
          my_role: "owner",
          owner_name: "Анна",
          group_name: null,
          updated_by_name: "Борис",
          status: "active",
          active_version: 2,
          latest_version: 3,
          has_unpublished_changes: true,
          created_at: "2026-10-01T10:00:00Z",
          updated_at: "2026-10-02T10:00:00Z",
          last_execution: null,
        },
      ]),
    });
    renderWithProviders(<AutomationsPage />);
    expect(screen.getByRole("link", { name: "Заявки из чата" })).toHaveAttribute("href", "/automations/a1");
    const table = within(screen.getByRole("table"));
    // ТЗ «удобство», п. 1: чья, кто менял, переключатель — без версии и последнего запуска.
    expect(table.getByText("Анна")).toBeInTheDocument();
    expect(table.getByText(/Борис ·/)).toBeInTheDocument();
    expect(table.getByRole("switch", { name: "Выключить" })).toBeChecked();
    expect(screen.queryByText("(работает v2)")).not.toBeInTheDocument();
  });
});
