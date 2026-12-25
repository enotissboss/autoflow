import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { queryResult, renderWithProviders } from "../test/render";
import { CredentialsPage } from "./CredentialsPage";

const cred = (id: string, type: string, name: string) => ({
  id,
  type,
  name,
  created_at: "2026-10-20T10:00:00Z",
  updated_at: "2026-10-20T10:00:00Z",
  used_in_automations: 1,
});

const details: Record<string, Record<string, unknown>> = {
  bot: {
    username: "shop_bot",
    first_name: "Магазин",
    can_join_groups: true,
    can_read_all_group_messages: false,
  },
  gs: { client_email: "robot@proj.iam.gserviceaccount.com", project_id: "proj-42" },
  or: { limit: 10, limit_remaining: 7.65, usage_monthly: 2.35 },
};
const checkCalls: string[] = [];

vi.mock("../api/queries/credentials", () => ({
  useCredentialTypes: () =>
    queryResult({
      data: [
        { type: "telegram_bot", title: "Telegram-бот", description: "", data_schema: {} },
        { type: "google_service_account", title: "Google", description: "", data_schema: {} },
        { type: "openrouter", title: "OpenRouter (ИИ)", description: "", data_schema: {} },
      ],
    }),
  useCredentials: () =>
    queryResult({
      data: [
        cred("bot", "telegram_bot", "Бот продаж"),
        cred("gs", "google_service_account", "Таблицы"),
        cred("or", "openrouter", "ИИ"),
      ],
    }),
  useCredentialInfo: (id: string, enabled: boolean) => {
    if (enabled) checkCalls.push(id);
    return queryResult({
      data: enabled
        ? {
            type: "",
            checked_at: "2026-10-24T10:00:00Z",
            check_ok: true,
            check_message: "Подключено",
            details: details[id],
          }
        : undefined,
    });
  },
  useCredentialUsages: (id: string, enabled: boolean) =>
    queryResult({
      data: enabled
        ? [{ automation_id: `a-${id}`, name: `Автоматизация ${id}`, status: "active" }]
        : undefined,
    }),
  useDeleteCredential: () => ({ mutate: () => {}, isPending: false }),
  useCreateCredential: () => ({ isPending: false, error: null }),
  useTestCredential: () => ({ isPending: false, error: null }),
  useRenameCredential: () => ({ isPending: false, error: null }),
}));

vi.mock("../api/queries/ai", () => ({
  useRefreshAiSpending: () => ({ mutate: () => {}, isPending: false }),
  useAiSpending: () =>
    queryResult({
      data: {
        key: {
          label: "sk-or-…",
          usage: 12.5,
          usage_daily: 0.01,
          usage_weekly: 0.5,
          usage_monthly: 3.21,
          limit: 20,
          limit_remaining: 7.65,
          limit_reset: "monthly",
          is_free_tier: false,
        },
        credits: { total_credits: 50, total_usage: 12.35, balance: 37.65 },
        error: null,
        fetched_at: "2026-10-23T12:00:00Z",
        month_start: "2026-10-01T00:00:00Z",
        automations_total: 2.4,
        automations_requests: 10,
        automations: [],
      },
    }),
}));

describe("страница «Подключения»", () => {
  it("строки свёрнуты и одинаковы: сведения не грузятся, полос расходов нет", () => {
    renderWithProviders(<CredentialsPage />);
    expect(screen.getAllByRole("button", { name: "Показать сведения" })).toHaveLength(3);
    expect(screen.queryByText(/за месяц/)).not.toBeInTheDocument();
    expect(checkCalls).toEqual([]);
  });

  it("развёрнутая строка — сведения своего типа", () => {
    renderWithProviders(<CredentialsPage />);
    const [bot, gs, or] = screen.getAllByRole("button", { name: "Показать сведения" });
    fireEvent.click(bot);
    expect(screen.getByRole("link", { name: /t.me\/shop_bot/ })).toHaveAttribute(
      "href",
      "https://t.me/shop_bot",
    );
    expect(screen.getByText(/Магазин · @shop_bot/)).toBeInTheDocument();
    expect(screen.getByText(/setprivacy/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Автоматизация bot" })).toHaveAttribute(
      "href",
      "/automations/a-bot",
    );
    fireEvent.click(gs);
    expect(screen.getByText("robot@proj.iam.gserviceaccount.com")).toBeInTheDocument();
    expect(screen.getByText("proj-42")).toBeInTheDocument();
    expect(screen.getByText(/как редактора/)).toBeInTheDocument();
    fireEvent.click(or);
    expect(screen.getByText("$37.65")).toBeInTheDocument();
    expect(screen.getByText(/\$3.21/)).toBeInTheDocument();
    expect(checkCalls).toContain("bot");
  });
});
