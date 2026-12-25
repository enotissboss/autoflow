import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import type { TemplateOption } from "../flow-editor/templates";
import { BlockSettingsForm } from "./BlockSettingsForm";

const send: BlockDefinition = {
  type: "telegram.send_photo",
  version: 1,
  category: "action",
  title: "Отправить фото в Telegram",
  description: "",
  ports: [],
  settings_schema: {
    type: "object",
    required: ["chat_id", "photo", "text"],
    properties: {
      chat_id: {
        type: "string",
        title: "ID чата",
        description: "Число (группы — с минусом) или @username канала",
      },
      photo: { type: "string", title: "Фото (file_id)" },
      text: { type: "string", title: "Подпись", minLength: 1 },
      count: { type: "integer", title: "Сколько", minimum: 1 },
    },
  },
  output_schema: {},
};

const opt = (path: string, label: string, kind: TemplateOption["kind"]): TemplateOption => ({
  nodeId: "n1",
  group: "Сообщение в Telegram",
  blockIcon: "📨",
  path,
  label,
  icon: "",
  kind,
  value: `{{ n1.${path} }}`,
});
const templates = [opt("message.chat.id", "ID чата", "chat"), opt("photo.file_id", "Фото", "file")];
const SAME_CHAT = "В тот же чат, откуда пришло сообщение («Сообщение в Telegram»)";

const render = (settings: Record<string, unknown>, onChange = vi.fn()) => {
  renderWithProviders(
    <BlockSettingsForm
      block={send}
      settings={settings}
      onChange={onChange}
      templates={templates}
      describe={() => ({ icon: "", label: "", source: null })}
    />,
  );
  return onChange;
};

describe("вопросы вместо ID", () => {
  it("«Куда отправить»: по умолчанию тот же чат, ID не виден", () => {
    const onChange = render({});
    expect(screen.getByText("Куда отправить")).toBeInTheDocument();
    expect(screen.queryByText(/ID чата/)).not.toBeInTheDocument();
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ chat_id: "{{ n1.message.chat.id }}" }));
  });

  it("выбран шаблон — понятная подпись; «в другой чат» — ручной ввод с подсказкой формата", () => {
    render({ chat_id: "{{ n1.message.chat.id }}", photo: "{{ n1.photo.file_id }}" });
    expect(screen.getByDisplayValue(SAME_CHAT)).toBeInTheDocument();
    expect(screen.getByText("Какое фото отправить")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Фото из «Сообщение в Telegram»")).toBeInTheDocument();
    expect(screen.queryByText(/с минусом/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByDisplayValue(SAME_CHAT));
    fireEvent.click(within(screen.getByRole("listbox")).getByText("В другой чат — ввести ID или @канал"));
    expect(screen.getByText(/с минусом/)).toBeInTheDocument();
  });

  it("ручной ID чата — сразу ручной ввод", () => {
    render({ chat_id: "-100123" });
    expect(screen.getByDisplayValue("В другой чат — ввести ID или @канал")).toBeInTheDocument();
  });

  it("ошибки по-русски", () => {
    render({ chat_id: "{{ n1.message.chat.id }}", text: "", count: 0 });
    expect(screen.getAllByText("Заполните это поле").length).toBeGreaterThan(0);
    expect(screen.getByText("Не меньше 1")).toBeInTheDocument();
    expect(screen.queryByText(/must /)).not.toBeInTheDocument();
  });
});
