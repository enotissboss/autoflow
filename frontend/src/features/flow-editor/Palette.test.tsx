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
    expect(screen.getByText("Сообщение в Telegram")).toBeInTheDocument();
    expect(screen.queryByText("Сравнить текст")).not.toBeInTheDocument();
  });

  it("раскрытие запоминается; триггеров 10 — «Запуск» серый", () => {
    const { unmount } = renderWithProviders(
      <Palette blocks={blocks} hasTrigger triggersFull onAdd={vi.fn()} />,
    );
    expect(screen.getByText("Триггеров уже 10 — больше нельзя")).toBeInTheDocument();
    fireEvent.click(group(/Условия · 1/));
    expect(screen.getByText("Сравнить текст")).toBeInTheDocument();
    unmount();
    renderWithProviders(<Palette blocks={blocks} hasTrigger onAdd={vi.fn()} />);
    expect(group(/Условия · 1/)).toHaveAttribute("aria-expanded", "true");
  });

  it("поиск раскрывает найденное по синонимам и прячет пустые группы", () => {
    renderWithProviders(<Palette blocks={blocks} hasTrigger={false} onAdd={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Найти блок"), { target: { value: "если" } });
    expect(screen.getByText("Сравнить текст")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Telegram ·/ })).not.toBeInTheDocument();
    // Старый «Текст содержит» в палитре не показывается.
    expect(screen.queryByText("Текст содержит")).not.toBeInTheDocument();
  });

  it("клик добавляет блок; только название, описание — подсказкой; ключ у блоков с подключением", () => {
    const onAdd = vi.fn();
    renderWithProviders(<Palette blocks={blocks} hasTrigger={false} empty onAdd={onAdd} />);
    expect(screen.getByTitle("Нужен бот")).toBeInTheDocument();
    expect(screen.queryByText("Описание: Сообщение в Telegram")).not.toBeInTheDocument();
    expect(screen.getByTitle("Описание: Сообщение в Telegram")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Сообщение в Telegram"));
    expect(onAdd).toHaveBeenCalledWith(blocks[0]);
    expect(screen.queryByText("Недавние")).not.toBeInTheDocument();
  });

  it("заметка — в «Служебных»", () => {
    const onAddNote = vi.fn();
    renderWithProviders(<Palette blocks={blocks} hasTrigger onAdd={vi.fn()} onAddNote={onAddNote} />);
    fireEvent.click(group(/Служебные/));
    fireEvent.click(screen.getByText("Заметка"));
    expect(onAddNote).toHaveBeenCalled();
  });
});
