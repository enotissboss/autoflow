import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { Palette } from "./Palette";

const def = (type: string, category: string, title: string, credential_type?: string) =>
  ({
    type,
    version: 1,
    category,
    title,
    description: `Описание: ${title}`,
    ports: [],
    settings_schema: {},
    output_schema: {},
    credential_type,
  }) as unknown as BlockDefinition;

const blocks = [
  def("telegram.message_received", "trigger", "Сообщение в Telegram", "telegram_bot"),
  def("telegram.send_message", "action", "Отправить сообщение в Telegram", "telegram_bot"),
  def("condition.text", "condition", "Сравнить текст"),
  def("condition.text_contains", "condition", "Текст содержит"),
  def("ai.ask", "transform", "Запрос к ИИ", "openrouter"),
];

/** Семейство «Telegram» с тремя действиями и вариантом «по списку». */
const telegram = [
  def("telegram.send_message", "action", "Отправить сообщение в Telegram", "telegram_bot"),
  def("telegram.send_each", "action", "Сообщения по списку", "telegram_bot"),
  def("telegram.send_photo", "action", "Отправить фото в Telegram", "telegram_bot"),
  def("telegram.forward_message", "action", "Переслать сообщение в Telegram", "telegram_bot"),
];

const group = (name: RegExp) => screen.getByRole("button", { name });

describe("палитра", () => {
  beforeEach(() => localStorage.clear());

  it("группы свёрнуты, со счётчиками; на пустой схеме раскрыт «Запуск»", () => {
    renderWithProviders(
      <Palette blocks={blocks} hasTrigger={false} empty onAdd={vi.fn()} onAddNote={vi.fn()} />,
    );
    expect(group(/Запуск · 1/)).toHaveAttribute("aria-expanded", "true");
    expect(group(/Telegram · 1/)).toHaveAttribute("aria-expanded", "false");
    expect(group(/Служебные · 1/)).toBeInTheDocument();
    expect(screen.getByText("Событие в Telegram")).toBeInTheDocument();
    expect(screen.queryByText("Условие")).not.toBeInTheDocument();
  });

  it("раскрытие запоминается; триггеров 10 — «Запуск» серый", () => {
    const { unmount } = renderWithProviders(
      <Palette blocks={blocks} hasTrigger triggersFull onAdd={vi.fn()} />,
    );
    expect(screen.getByText("Триггеров уже 10 — больше нельзя")).toBeInTheDocument();
    fireEvent.click(group(/Условия · 1/));
    expect(screen.getByText("Условие")).toBeInTheDocument();
    unmount();
    renderWithProviders(<Palette blocks={blocks} hasTrigger onAdd={vi.fn()} />);
    expect(group(/Условия · 1/)).toHaveAttribute("aria-expanded", "true");
  });

  it("поиск раскрывает найденное по синонимам и прячет пустые группы", () => {
    renderWithProviders(<Palette blocks={blocks} hasTrigger={false} onAdd={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Найти блок"), { target: { value: "если" } });
    expect(screen.getByText("Условие")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Telegram ·/ })).not.toBeInTheDocument();
    // Старый «Текст содержит» в палитре не показывается.
    expect(screen.queryByText("Текст содержит")).not.toBeInTheDocument();
  });

  it("у блока с неочевидным названием — «i» и описание всплывающим полем", async () => {
    const pdf = def("file.read_pdf", "action", "Прочитать PDF");
    const run = def("flow.run_for_each", "action", "Запустить для каждого");
    const stop = def("flow.stop", "action", "Завершить");
    renderWithProviders(<Palette blocks={[pdf, run, stop]} hasTrigger onAdd={vi.fn()} />);
    fireEvent.click(group(/Служебные · 2/));
    const item = screen.getByRole("button", { name: /Запустить для каждого/ });
    // Описание — во всплывающем поле, а не в подсказке браузера; у понятного «Завершить» — как раньше.
    expect(item).not.toHaveAttribute("title");
    expect(item).toHaveAttribute("aria-description", "Описание: Запустить для каждого");
    expect(item.querySelector(".aa-palette-item__hint")).not.toBeNull();
    expect(screen.getByRole("button", { name: /Завершить/ })).toHaveAttribute("title", "Описание: Завершить");
    fireEvent.mouseEnter(item);
    expect(await screen.findByText("Описание: Запустить для каждого")).toBeInTheDocument();
  });

  it("клик добавляет блок; только название, описание — подсказкой; ключ у блоков с подключением", () => {
    const onAdd = vi.fn();
    renderWithProviders(<Palette blocks={blocks} hasTrigger={false} empty onAdd={onAdd} />);
    expect(screen.getByTitle("Нужен бот")).toBeInTheDocument();
    // У семейства из одного действия клик сразу добавляет блок, подсказка — описание семейства.
    expect(screen.getByTitle(/Запускает схему, когда в чате пишут/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Событие в Telegram"));
    expect(onAdd).toHaveBeenCalledWith(blocks[0]);
    expect(screen.queryByText("Недавние")).not.toBeInTheDocument();
  });

  it("семейство — один пункт: клик раскрывает действия, «по списку» не отдельное действие", () => {
    const onAdd = vi.fn();
    renderWithProviders(<Palette blocks={telegram} hasTrigger onAdd={onAdd} />);
    fireEvent.click(group(/Telegram · 1/));
    const family = screen.getByRole("button", { name: /^Telegram\s*🔑/ });
    expect(family).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(family);
    expect(screen.getByText("Отправить фото")).toBeInTheDocument();
    expect(screen.queryByText("Сообщения по списку")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("Переслать сообщение"));
    expect(onAdd).toHaveBeenCalledWith(telegram[3]);
  });

  it("поиск находит действие внутри семейства", () => {
    renderWithProviders(<Palette blocks={telegram} hasTrigger onAdd={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Найти блок"), { target: { value: "переслать" } });
    expect(screen.getByRole("button", { name: /^Telegram\s*🔑/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Переслать сообщение")).toBeInTheDocument();
    expect(screen.queryByText("Отправить фото")).not.toBeInTheDocument();
  });

  it("заметка — в «Служебных»", () => {
    const onAddNote = vi.fn();
    renderWithProviders(<Palette blocks={blocks} hasTrigger onAdd={vi.fn()} onAddNote={onAddNote} />);
    fireEvent.click(group(/Служебные/));
    fireEvent.click(screen.getByText("Заметка"));
    expect(onAddNote).toHaveBeenCalled();
  });
});
