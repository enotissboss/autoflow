import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { queryResult, renderWithProviders } from "../../test/render";
import type { DescribeTemplate, TemplateOption } from "../flow-editor/templates";
import { BlockSettingsForm } from "./BlockSettingsForm";
import { nodeErrorsToSchema } from "./errorSchema";

vi.mock("../../api/queries/credentials", () => ({
  useCredentialTypes: () =>
    queryResult({
      data: [
        {
          type: "google_service_account",
          title: "Google (сервисный аккаунт)",
          description: "",
          data_schema: { properties: { key_json: {} } },
        },
      ],
    }),
  useCreateCredential: () => ({ isPending: false, error: null }),
  useTestCredential: () => ({ isPending: false, error: null }),
  useRenameCredential: () => ({ isPending: false, error: null }),
  useCredentials: () =>
    queryResult({
      data: [
        {
          id: "c1",
          type: "google_service_account",
          name: "Мой Google",
          created_at: "",
          updated_at: "",
          used_in_automations: 0,
        },
      ],
    }),
}));

const block: BlockDefinition = {
  type: "google_sheets.append_row",
  version: 1,
  category: "action",
  title: "Добавить строку",
  description: "",
  credential_type: "google_service_account",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {
    type: "object",
    required: ["credential_id", "sheet"],
    properties: {
      credential_id: { type: "string", format: "uuid", title: "Google-аккаунт" },
      sheet: { type: "string", title: "Лист" },
    },
  },
  output_schema: {},
};

const option = (path: string, label: string, sample?: string): TemplateOption => ({
  nodeId: "n1",
  group: "Сообщение в Telegram",
  blockIcon: "📨",
  path,
  label,
  icon: "💬",
  kind: null,
  value: `{{ n1.${path} }}`,
  sample,
});
const templates = [
  option("message.text", "Текст сообщения", "Привет"),
  option("message.from.first_name", "Имя отправителя"),
];
const describeTpl: DescribeTemplate = (nodeId, path, raw) => {
  const o = templates.find((t) => t.nodeId === nodeId && t.path === path);
  return o ? { icon: o.icon, label: o.label, source: o.group } : { icon: "⚠️", label: raw, source: null };
};

const stepsBlock: BlockDefinition = {
  type: "browser.actions",
  version: 1,
  category: "action",
  title: "Действия на сайте",
  description: "",
  credential_type: null,
  ports: [{ id: "default", title: "Успех" }],
  settings_schema: {
    type: "object",
    properties: {
      steps: {
        type: "array",
        title: "Шаги",
        items: {
          type: "object",
          properties: {
            kind: {
              type: "string",
              title: "Действие",
              default: "open",
              oneOf: [
                { const: "open", title: "Перейти на страницу" },
                { const: "click", title: "Нажать по надписи" },
              ],
            },
            url: { type: "string", title: "Адрес", default: "", "x-show-if": { kind: "open" } },
            text: { type: "string", title: "Надпись", default: "", "x-show-if": { kind: "click" } },
          },
        },
      },
    },
  },
  output_schema: {},
};

const advancedBlock: BlockDefinition = {
  type: "telegram.send_photo",
  version: 1,
  category: "action",
  title: "Отправить фото",
  description: "",
  credential_type: null,
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {
    type: "object",
    properties: {
      caption: { type: "string", title: "Подпись", default: "" },
      thread_id: { type: "string", title: "Топик", default: "", "x-advanced": true },
      silent: { type: "boolean", title: "Без звука", default: false, "x-advanced": true },
    },
  },
  output_schema: {},
};

describe("BlockSettingsForm", () => {
  it("редкие поля — за «+ Добавить параметр»; заполненное видно сразу, крестик убирает", async () => {
    const onChange = vi.fn();
    renderWithProviders(
      <BlockSettingsForm
        block={advancedBlock}
        settings={{ caption: "", thread_id: "", silent: true }}
        onChange={onChange}
        templates={templates}
        describe={describeTpl}
      />,
    );
    expect(screen.getByText("Подпись")).toBeInTheDocument();
    expect(screen.queryByText("Топик")).not.toBeInTheDocument();
    expect(screen.getByText("Без звука")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "+ Добавить параметр" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Топик" }));
    expect(screen.getByText("Топик")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "+ Добавить параметр" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Убрать параметр «Без звука»" }));
    expect(onChange).toHaveBeenLastCalledWith({ caption: "", thread_id: "", silent: false });
  });

  it("поля элемента списка — по его собственному «Действию»", () => {
    renderWithProviders(
      <BlockSettingsForm
        block={stepsBlock}
        settings={{ steps: [{ kind: "open", url: "https://example.com" }, { kind: "click", text: "Войти" }] }}
        onChange={() => {}}
        templates={templates}
        describe={describeTpl}
      />,
    );
    expect(screen.getAllByText("Адрес")).toHaveLength(1);
    expect(screen.getAllByText("Надпись")).toHaveLength(1);
  });

  it("строит форму по settings_schema и показывает ошибку сервера у поля", () => {
    renderWithProviders(
      <BlockSettingsForm
        block={block}
        settings={{ credential_id: "c1" }}
        onChange={() => {}}
        templates={templates}
        describe={describeTpl}
        extraErrors={
          nodeErrorsToSchema([
            { loc: ["nodes", "n3", "settings", "sheet"], msg: "Обязательное поле", type: "missing" },
          ]).schema
        }
      />,
    );
    expect(screen.getByText("Лист")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Мой Google")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ Добавить подключение" })).toBeInTheDocument();
    expect(screen.getByText("Обязательное поле")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ Данные из прошлых блоков" })).toBeInTheDocument();
  });

  it("показывает шаблоны чипами; крестик убирает чип из строки", () => {
    const onChange = vi.fn();
    renderWithProviders(
      <BlockSettingsForm
        block={block}
        settings={{ sheet: "Лист {{ n1.message.text }} от {{ n9.x }}" }}
        onChange={onChange}
        templates={templates}
        describe={describeTpl}
      />,
    );
    const field = screen.getByRole("textbox", { name: "Лист" });
    expect(field).toHaveTextContent("Текст сообщения");
    expect(field).toHaveTextContent("Сообщение в Telegram");
    expect(field).toHaveTextContent("{{ n9.x }}");
    expect(field).not.toHaveTextContent("n1.message.text");
    fireEvent.mouseDown(field.querySelector('[data-template="{{ n1.message.text }}"] [data-chip-remove]')!);
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ sheet: "Лист  от {{ n9.x }}" }));
  });

  it("список данных: группы по блокам, пример значения; выбор вставляет шаблон", async () => {
    const onChange = vi.fn();
    renderWithProviders(
      <BlockSettingsForm
        block={block}
        settings={{ sheet: "Имя: " }}
        onChange={onChange}
        templates={templates}
        describe={describeTpl}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "+ Данные из прошлых блоков" }));
    expect(await screen.findByRole("group", { name: "Сообщение в Telegram" })).toBeInTheDocument();
    expect(screen.getByText("Привет")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("option", { name: /Имя отправителя/ }));
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ sheet: "Имя: {{ n1.message.from.first_name }}" }),
    );
  });

  it("«Показать как код» — сырая строка в обычном поле", () => {
    renderWithProviders(
      <BlockSettingsForm
        block={block}
        settings={{ sheet: "{{ n1.message.text }}" }}
        onChange={() => {}}
        templates={templates}
        describe={describeTpl}
        codeView
      />,
    );
    expect(screen.getByDisplayValue("{{ n1.message.text }}")).toBeInTheDocument();
  });
});

describe("выбор подключения", () => {
  it("не выбрано — подсказка вместо красной ошибки, кнопка открывает мастер", async () => {
    renderWithProviders(
      <BlockSettingsForm
        block={block}
        settings={{}}
        onChange={() => {}}
        templates={[]}
        describe={describeTpl}
      />,
    );
    expect(screen.getByText(/Не выбран Google-аккаунт/)).toBeInTheDocument();
    expect(screen.queryByText(/must have required property 'Google-аккаунт'/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "+ Добавить подключение" }));
    expect(await screen.findByRole("link", { name: /Создать проект/ })).toHaveAttribute(
      "href",
      "https://console.cloud.google.com/projectcreate",
    );
  });
});
