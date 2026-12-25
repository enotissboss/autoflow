import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CredentialType } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { CredentialWizard } from "./CredentialWizard";

const created = {
  id: "c1",
  type: "telegram_bot",
  name: "Telegram-бот",
  created_at: "",
  updated_at: "",
  used_in_automations: 0,
};
const create = vi.fn(async (body: { type: string; name: string }) => ({
  ...created,
  type: body.type,
  name: body.name,
}));
const test = vi.fn(async () => ({ ok: true, message: "Подключено: @shop_bot" }));
const rename = vi.fn(async ({ name }: { name: string }) => ({ ...created, name }));

const mutation = (fn: (...a: never[]) => unknown) => ({
  mutateAsync: fn,
  isPending: false,
  error: null,
});

vi.mock("../../api/queries/credentials", () => ({
  useCreateCredential: () => mutation(create),
  useTestCredential: () => mutation(test),
  useRenameCredential: () => mutation(rename),
}));

const types: CredentialType[] = [
  {
    type: "telegram_bot",
    title: "Telegram-бот",
    description: "",
    data_schema: { properties: { token: {} } },
    login: false,
  },
  {
    type: "google_service_account",
    title: "Google (сервисный аккаунт)",
    description: "",
    data_schema: { properties: { key_json: {} } },
    login: false,
  },
];

describe("мастер подключения", () => {
  it("Telegram: шаги со ссылкой на BotFather, токен, «Бот @… найден», имя по @username", async () => {
    const onDone = vi.fn();
    renderWithProviders(
      <CredentialWizard types={types} initialType="telegram_bot" onCancel={() => {}} onDone={onDone} />,
    );
    expect(screen.getByRole("link", { name: /Открыть @BotFather/ })).toHaveAttribute(
      "href",
      "https://t.me/BotFather",
    );
    fireEvent.click(screen.getByRole("button", { name: "Готово, дальше" }));
    expect(screen.getByText("/newbot")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Сразу к вставке/ }));
    fireEvent.change(screen.getByLabelText("Токен бота"), { target: { value: "123456789:AAtoken" } });
    fireEvent.click(screen.getByRole("button", { name: "Проверить и сохранить" }));
    expect(await screen.findByText("✅ Бот @shop_bot найден")).toBeInTheDocument();
    expect(create).toHaveBeenCalledWith({
      type: "telegram_bot",
      name: "Telegram-бот",
      data: { token: "123456789:AAtoken" },
    });
    expect(rename).toHaveBeenCalledWith({ id: "c1", name: "@shop_bot" });
    fireEvent.click(screen.getByRole("button", { name: "Готово" }));
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ id: "c1", name: "@shop_bot" }));
  });

  it("без типа — выбор, что подключаем", () => {
    renderWithProviders(<CredentialWizard types={types} onCancel={() => {}} onDone={() => {}} />);
    fireEvent.click(screen.getByText("Google (сервисный аккаунт)"));
    expect(screen.getByRole("link", { name: /Создать проект/ })).toHaveAttribute(
      "href",
      "https://console.cloud.google.com/projectcreate",
    );
  });

  it("Google: файл ключа — email до отправки, чужой файл — понятная ошибка", async () => {
    renderWithProviders(
      <CredentialWizard
        types={types}
        initialType="google_service_account"
        onCancel={() => {}}
        onDone={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Сразу к вставке/ }));
    const input = screen.getByTestId("key-file");
    const good = new File(
      [
        JSON.stringify({
          type: "service_account",
          client_email: "bot@p.iam.gserviceaccount.com",
          private_key: "k",
        }),
      ],
      "key.json",
    );
    fireEvent.change(input, { target: { files: [good] } });
    expect(await screen.findByText(/bot@p.iam.gserviceaccount.com/)).toBeInTheDocument();
    fireEvent.change(input, { target: { files: [new File(["{}"], "other.json")] } });
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Это не ключ сервисного аккаунта"),
    );
  });
});
