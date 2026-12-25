import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/errors";
import { renderWithProviders } from "../test/render";
import { CreateAutomationModal } from "./CreateAutomationModal";

const mutate = vi.fn();
let mutationState: { error: unknown; isPending: boolean } = { error: null, isPending: false };

vi.mock("../api/queries/automations", () => ({
  useCreateAutomation: () => ({ mutate, reset: vi.fn(), ...mutationState }),
}));

describe("CreateAutomationModal", () => {
  beforeEach(() => {
    mutate.mockReset();
    mutationState = { error: null, isPending: false };
  });

  it("не отправляет пустое имя и подсвечивает поле", async () => {
    renderWithProviders(<CreateAutomationModal opened onClose={() => {}} onCreated={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Создать" }));
    expect(await screen.findByText("Обязательное поле")).toBeInTheDocument();
    expect(mutate).not.toHaveBeenCalled();
  });

  it("отправляет имя и описание", async () => {
    renderWithProviders(<CreateAutomationModal opened onClose={() => {}} onCreated={() => {}} />);
    await userEvent.type(screen.getByLabelText(/Название/), "  Заявки ");
    await userEvent.type(screen.getByLabelText("Описание"), "из чата");
    await userEvent.click(screen.getByRole("button", { name: "Создать" }));
    expect(mutate).toHaveBeenCalledWith({ name: "Заявки", description: "из чата" }, expect.anything());
  });

  it("показывает details из 422 у нужного поля", async () => {
    mutationState = {
      isPending: false,
      error: new ApiError(422, {
        code: "validation_error",
        message: "Проверьте заполнение полей",
        request_id: "r",
        details: [{ loc: ["body", "name"], msg: "Такое имя уже есть", type: "duplicate" }],
      }),
    };
    renderWithProviders(<CreateAutomationModal opened onClose={() => {}} onCreated={() => {}} />);
    const input = await screen.findByLabelText(/Название/);
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("Такое имя уже есть")).toBeInTheDocument();
  });
});
