import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CredentialType } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { CredentialWizard } from "./CredentialWizard";

const create = vi.fn(async (body: { type: string; name: string; data: Record<string, unknown> }) => ({
  id: "c1",
  group_id: null,
  type: body.type,
  name: body.name,
  created_at: "",
  updated_at: "",
  used_in_automations: 0,
}));
const test = vi.fn(async () => ({ ok: true, message: "Подключено: sales@shop.ru" }));
const mutation = (fn: (...a: never[]) => unknown) => ({ mutateAsync: fn, isPending: false, error: null });

vi.mock("../../api/queries/credentials", () => ({
  useCreateCredential: () => mutation(create),
  useTestCredential: () => mutation(test),
  useRenameCredential: () => mutation(vi.fn()),
}));

const email: CredentialType = {
  type: "email",
  title: "Почта",
  description: "",
  login: false,
  data_schema: {
    properties: {
      provider: {},
      address: {},
      password: {},
      sender_name: {},
      smtp_host: {},
      smtp_port: {},
      imap_host: {},
      imap_port: {},
    },
  },
};

describe("мастер с несколькими полями", () => {
  it("почта: шаги с инструкцией, поля, серверы только для своего сервера", async () => {
    renderWithProviders(<CredentialWizard types={[email]} initialType="email" onCancel={() => {}} onDone={() => {}} />);
    expect(screen.getByText("Включите доступ почтовых программ")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Сразу к вставке/ }));
    expect(screen.queryByLabelText(/Сервер отправки/)).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Адрес почты/), { target: { value: "sales@shop.ru" } });
    fireEvent.change(screen.getByLabelText(/Пароль приложения/), { target: { value: "app-pass" } });
    fireEvent.click(screen.getByRole("button", { name: "Проверить и сохранить" }));
    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(create.mock.calls[0][0].data).toEqual({
      provider: "yandex",
      address: "sales@shop.ru",
      password: "app-pass",
      sender_name: "",
    });
  });

  it("пустое обязательное поле — подсказка, без запроса", () => {
    create.mockClear();
    renderWithProviders(<CredentialWizard types={[email]} initialType="email" onCancel={() => {}} onDone={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /Сразу к вставке/ }));
    fireEvent.click(screen.getByRole("button", { name: "Проверить и сохранить" }));
    expect(screen.getByText("Заполните поле «Адрес почты»")).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
  });
});
