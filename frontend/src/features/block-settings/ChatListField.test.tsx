import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { queryResult, renderWithProviders } from "../../test/render";
import { BlockSettingsForm } from "./BlockSettingsForm";

vi.mock("../../api/queries/executions", () => ({
  useExecutions: () => queryResult({ data: { items: [{ id: "e1" }], total: 1, limit: 5, offset: 0 } }),
  useExecutionDetails: () => [
    queryResult({ data: { trigger_payload: { message: { chat: { id: -100777, title: "Заявки" } } } } }),
  ],
}));

const trigger: BlockDefinition = {
  type: "telegram.message_received",
  version: 2,
  category: "trigger",
  title: "Сообщение в Telegram",
  description: "",
  ports: [],
  settings_schema: {
    type: "object",
    properties: { chat_ids: { type: "array", items: { type: "integer" }, title: "Чаты (пусто — все)" } },
  },
  output_schema: {},
};

const render = (chat_ids: number[], onChange = vi.fn()) => {
  renderWithProviders(
    <BlockSettingsForm
      block={trigger}
      settings={{ chat_ids }}
      onChange={onChange}
      templates={[]}
      describe={() => ({ icon: "", label: "", source: null })}
      automationId="a1"
    />,
  );
  return onChange;
};

describe("«Откуда слушаем сообщения»", () => {
  it("пустой список — «из всех чатов», без сырого массива", () => {
    render([]);
    expect(screen.getByDisplayValue("Из всех чатов, где есть бот")).toBeInTheDocument();
    expect(screen.queryByText(/Чаты \(пусто — все\)/)).not.toBeInTheDocument();
  });

  it("список: крестик убирает, ввод добавляет, ошибка понятная, чаты из запусков", () => {
    const onChange = render([-1004345356318]);
    expect(screen.getByDisplayValue("Только из выбранных чатов")).toBeInTheDocument();
    expect(screen.getByText("-1004345356318")).toBeInTheDocument();

    const input = screen.getByLabelText("ID чата");
    fireEvent.change(input, { target: { value: "@channel" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByText(/Похоже на имя/)).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "-100555" } });
    fireEvent.click(screen.getByRole("button", { name: "Добавить" }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ chat_ids: [-1004345356318, -100555] }),
    );

    fireEvent.click(screen.getByRole("button", { name: "+ Заявки (-100777)" }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ chat_ids: [-1004345356318, -100555, -100777] }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Убрать чат -1004345356318" }));
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ chat_ids: [-100555, -100777] }));
  });
});

describe("«Из всех, кроме выбранных» (exclude_chat_ids)", () => {
  const withExclude: BlockDefinition = {
    ...trigger,
    settings_schema: {
      type: "object",
      properties: {
        chat_ids: { type: "array", items: { type: "integer" }, title: "Чаты (пусто — все)" },
        exclude_chat_ids: { type: "array", items: { type: "integer" }, title: "Кроме чатов" },
      },
    },
  };
  const renderEx = (settings: Record<string, unknown>, onChange = vi.fn()) => {
    renderWithProviders(
      <BlockSettingsForm
        block={withExclude}
        settings={settings}
        onChange={onChange}
        templates={[]}
        describe={() => ({ icon: "", label: "", source: null })}
        automationId="a1"
      />,
    );
    return onChange;
  };

  it("чёрный список — режим того же поля, отдельным полем не рисуется", () => {
    renderEx({ chat_ids: [], exclude_chat_ids: [-100555] });
    expect(screen.getByDisplayValue("Из всех, кроме выбранных")).toBeInTheDocument();
    expect(screen.getByText("-100555")).toBeInTheDocument();
    expect(screen.queryByText("Кроме чатов")).not.toBeInTheDocument();
  });

  it("добавление в режиме «кроме» пишет exclude_chat_ids, chat_ids пуст", () => {
    const onChange = renderEx({ chat_ids: [], exclude_chat_ids: [-100555] });
    fireEvent.change(screen.getByLabelText("ID чата"), { target: { value: "-100666" } });
    fireEvent.click(screen.getByRole("button", { name: "Добавить" }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ chat_ids: [], exclude_chat_ids: [-100555, -100666] }),
    );
  });

  it("смена «только» → «кроме» переносит список", () => {
    const onChange = renderEx({ chat_ids: [-100555], exclude_chat_ids: [] });
    fireEvent.click(screen.getByDisplayValue("Только из выбранных чатов"));
    fireEvent.click(screen.getByRole("option", { name: "Из всех, кроме выбранных" }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ chat_ids: [], exclude_chat_ids: [-100555] }),
    );
  });

  it("у блока без exclude_chat_ids варианта «кроме» нет", () => {
    render([-100555]);
    fireEvent.click(screen.getByDisplayValue("Только из выбранных чатов"));
    expect(screen.queryByRole("option", { name: "Из всех, кроме выбранных" })).not.toBeInTheDocument();
  });
});
