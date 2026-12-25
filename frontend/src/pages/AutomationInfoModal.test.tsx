import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../test/render";
import { AutomationInfoModal } from "./AutomationInfoModal";

const mutate = vi.fn();
let mutationState: { error: unknown; isPending: boolean } = { error: null, isPending: false };

vi.mock("../api/queries/automations", () => ({
  useUpdateAutomation: () => ({ mutate, reset: vi.fn(), ...mutationState }),
}));

const a = { id: "a1", name: "Заявки", description: "С сайта" };
const open = (onClose = () => {}) =>
  renderWithProviders(<AutomationInfoModal automation={a} opened onClose={onClose} />);

describe("AutomationInfoModal", () => {
  beforeEach(() => {
    mutate.mockReset();
    mutationState = { error: null, isPending: false };
  });

  it("не сохраняет пустое имя", async () => {
    open();
    await userEvent.clear(screen.getByRole("textbox", { name: /^Название/ }));
    await userEvent.type(screen.getByRole("textbox", { name: /^Название/ }), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(await screen.findByText("Название не может быть пустым")).toBeInTheDocument();
    expect(mutate).not.toHaveBeenCalled();
  });

  it("обрезает пробелы и отправляет имя и описание", async () => {
    open();
    await userEvent.clear(screen.getByRole("textbox", { name: /^Название/ }));
    await userEvent.type(screen.getByRole("textbox", { name: /^Название/ }), "  Лиды ");
    await userEvent.clear(screen.getByRole("textbox", { name: /^Описание/ }));
    await userEvent.type(screen.getByRole("textbox", { name: /^Описание/ }), " из формы  ");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(mutate).toHaveBeenCalledWith(
      { id: "a1", name: "Лиды", description: "из формы" },
      expect.anything(),
    );
  });

  it("без изменений просто закрывается", async () => {
    const onClose = vi.fn();
    open(onClose);
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(mutate).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("описание не длиннее 500 и показывает счётчик", () => {
    open();
    expect(screen.getByRole("textbox", { name: /^Описание/ })).toHaveAttribute("maxLength", "500");
    expect(screen.getByText(/7 из 500/)).toBeInTheDocument();
  });
});
