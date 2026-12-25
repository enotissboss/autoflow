import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import { SheetAccessCheck } from "./SheetAccessCheck";

const mutate = vi.fn();
let state: { data?: { ok: boolean; message: string }; error: unknown; isPending: boolean } = {
  error: null,
  isPending: false,
};

vi.mock("../../api/queries/credentials", () => ({
  useCheckSheet: () => ({ mutate, reset: vi.fn(), ...state }),
}));

const LINK = "https://docs.google.com/spreadsheets/d/abc/edit";
const button = () => screen.getByRole("button", { name: "Проверить доступ к таблице" });

describe("«Проверить доступ к таблице»", () => {
  beforeEach(() => {
    mutate.mockReset();
    state = { error: null, isPending: false };
  });

  it("отправляет подключение и ссылку без пробелов", () => {
    renderWithProviders(<SheetAccessCheck credentialId="c1" spreadsheet={`  ${LINK} `} />);
    fireEvent.click(button());
    expect(mutate).toHaveBeenCalledWith({ id: "c1", spreadsheet: LINK });
  });

  it("без подключения или ссылки — кнопка неактивна и подсказка", () => {
    renderWithProviders(<SheetAccessCheck credentialId={undefined} spreadsheet={LINK} />);
    expect(button()).toBeDisabled();
    expect(screen.getByText(/Выберите подключение/)).toBeInTheDocument();
  });

  it("таблица из данных — не проверяем", () => {
    renderWithProviders(<SheetAccessCheck credentialId="c1" spreadsheet="{{ n1.text }}" />);
    expect(button()).toBeDisabled();
    expect(screen.getByText(/проверится при запуске/)).toBeInTheDocument();
  });

  it("показывает ответ сервера", () => {
    state = { data: { ok: false, message: "Нет доступа к таблице" }, error: null, isPending: false };
    renderWithProviders(<SheetAccessCheck credentialId="c1" spreadsheet={LINK} />);
    expect(screen.getByText("Нет доступа к таблице")).toBeInTheDocument();
  });
});
