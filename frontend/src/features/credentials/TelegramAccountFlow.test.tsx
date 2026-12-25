import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import { acceptedTypes, credentialLabel, fieldHint } from "./guides";
import { TelegramAccountFlow } from "./TelegramAccountFlow";

const credential = {
  id: "c9",
  group_id: null,
  type: "telegram_user",
  name: "@anna",
  created_at: "",
  updated_at: "",
  used_in_automations: 0,
};
const start = vi.fn(async () => ({ login_id: "L1", step: "code" }));
const code = vi.fn(async () => ({ login_id: "L1", step: "password", hint: "кот" }));
const password = vi.fn(async () => ({ login_id: "L1", step: "done", credential }));
const cancel = vi.fn();

const mutation = (fn: (...a: never[]) => unknown) => ({ mutateAsync: fn, isPending: false, error: null });

vi.mock("../../api/queries/credentials", () => ({
  useTelegramAccountLogin: () => ({
    start: mutation(start),
    code: mutation(code),
    password: mutation(password),
    cancel,
  }),
}));

describe("Telegram-аккаунт", () => {
  it("номер → код → пароль 2FA → подключено", async () => {
    const onDone = vi.fn();
    renderWithProviders(<TelegramAccountFlow onCancel={() => {}} onDone={onDone} />);
    expect(screen.getByRole("link", { name: /my.telegram.org/ })).toHaveAttribute("href", "https://my.telegram.org/apps");
    fireEvent.change(screen.getByLabelText("api_id"), { target: { value: "12345" } });
    fireEvent.change(screen.getByLabelText("api_hash"), { target: { value: "0123456789abcdef0123456789abcdef" } });
    fireEvent.change(screen.getByLabelText("Номер телефона аккаунта"), { target: { value: "+7 999 123-45-67" } });
    fireEvent.click(screen.getByRole("button", { name: "Получить код" }));
    await waitFor(() =>
      expect(start).toHaveBeenCalledWith({
        api_id: 12345,
        api_hash: "0123456789abcdef0123456789abcdef",
        phone: "+7 999 123-45-67",
        name: "",
      }),
    );

    fireEvent.change(await screen.findByLabelText("Код из Telegram"), { target: { value: " 54321 " } });
    fireEvent.click(screen.getByRole("button", { name: "Войти" }));
    await waitFor(() => expect(code).toHaveBeenCalledWith({ loginId: "L1", code: "54321" }));

    expect(await screen.findByText("Подсказка: кот")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Облачный пароль"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Войти" }));
    await waitFor(() => expect(password).toHaveBeenCalledWith({ loginId: "L1", password: "secret" }));

    expect(await screen.findByText(/Аккаунт подключён/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Готово" }));
    expect(onDone).toHaveBeenCalledWith(credential);
  });

  it("отмена после кода отменяет вход на сервере", async () => {
    const onCancel = vi.fn();
    renderWithProviders(<TelegramAccountFlow onCancel={onCancel} onDone={() => {}} />);
    fireEvent.change(screen.getByLabelText("api_id"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("api_hash"), { target: { value: "x" } });
    fireEvent.change(screen.getByLabelText("Номер телефона аккаунта"), { target: { value: "+79991234567" } });
    fireEvent.click(screen.getByRole("button", { name: "Получить код" }));
    await screen.findByLabelText("Код из Telegram");
    fireEvent.click(screen.getByRole("button", { name: "Отмена" }));
    expect(cancel).toHaveBeenCalledWith("L1");
    expect(onCancel).toHaveBeenCalled();
  });
});

describe("поле «бот или аккаунт»", () => {
  it("принимает оба типа и подписывает их", () => {
    expect(acceptedTypes("telegram")).toEqual(["telegram_bot", "telegram_user"]);
    expect(acceptedTypes("telegram_bot")).toEqual(["telegram_bot"]);
    expect(fieldHint("telegram")?.missing).toBe("Не выбран бот или аккаунт");
    expect(credentialLabel({ name: "Мой", type: "telegram_user" }, "telegram")).toBe("Мой · аккаунт");
    expect(credentialLabel({ name: "Бот", type: "telegram_bot" }, "telegram_bot")).toBe("Бот");
  });
});
