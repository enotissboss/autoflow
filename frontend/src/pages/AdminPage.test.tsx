import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { queryResult, renderWithProviders } from "../test/render";
import { AdminPage } from "./AdminPage";

const totals: Record<string, number> = { pending: 2, active: 5, blocked: 0 };
const refetch = vi.fn();
let systemData: unknown = undefined;

vi.mock("../api/queries/admin", () => ({
  useAdminUsers: (p: { status: string }) =>
    queryResult({
      data: {
        items:
          p.status === "pending" ? [{ id: "u1", name: "Анна", username: "anna", status: "pending" }] : [],
        total: totals[p.status],
        limit: 20,
        offset: 0,
      },
    }),
  useApproveUser: () => ({ mutate: vi.fn(), isPending: false }),
  useBlockUser: () => ({ mutate: vi.fn(), isPending: false }),
  useSystemCheck: () => ({ ...queryResult({ data: systemData }), refetch }),
  useArchive: () => queryResult({ data: { items: [], total: 3, limit: 20, offset: 0 } }),
  useArchivedSchema: () => queryResult({ data: undefined }),
  useRestoreArchived: () => ({ mutate: vi.fn(), isPending: false }),
  useDeleteArchived: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock("../api/queries/auth", () => ({ useMe: () => queryResult({ data: { id: "me" } }) }));
vi.mock("../api/queries/blocks", () => ({ useBlocks: () => queryResult({ data: [] }) }));

describe("Админка", () => {
  it("разделы со счётчиками, заявки раскрыты", () => {
    renderWithProviders(<AdminPage />);
    for (const name of ["Новые заявки", "Текущие пользователи", "Заблокированные", "Проверка системы", "Архив схем"])
      expect(screen.getByRole("button", { name: new RegExp(name) })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Новые заявки/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: /Текущие пользователи/ })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByRole("button", { name: /Текущие пользователи 5/ })).toBeInTheDocument();
    expect(screen.getByText("Анна")).toBeInTheDocument();
  });

  it("проверка системы — по кнопке, с результатами", () => {
    systemData = {
      checked_at: "2026-10-24T10:00:00Z",
      ok: false,
      checks: [
        { key: "postgres", title: "База данных (PostgreSQL)", ok: true, message: "доступна", details: [] },
        {
          key: "triggers",
          title: "Триггеры включённых автоматизаций",
          ok: false,
          message: "с ошибкой: 1",
          details: ["«Заявки»: токен отозван"],
        },
      ],
    };
    renderWithProviders(<AdminPage />);
    fireEvent.click(screen.getByRole("button", { name: /Проверка системы/ }));
    fireEvent.click(screen.getByRole("button", { name: "Проверить ещё раз" }));
    expect(refetch).toHaveBeenCalled();
    expect(screen.getByText("есть проблемы")).toBeInTheDocument();
    expect(screen.getByText("«Заявки»: токен отозван")).toBeInTheDocument();
  });
});
