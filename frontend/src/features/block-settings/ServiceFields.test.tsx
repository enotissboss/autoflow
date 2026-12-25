import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { queryResult, renderWithProviders } from "../../test/render";
import type { DescribeTemplate } from "../flow-editor/templates";
import { BlockSettingsForm } from "./BlockSettingsForm";

// Аргументы (подключение, список, родитель) запоминает сам vi.fn.
const options = vi.fn((...args: [string | null, string, string]) =>
  args[0] ? queryResult({ data: { options: [{ value: "C1:NEW", label: "Новая заявка" }], error: null } }) : queryResult({}),
);

vi.mock("../../api/queries/credentials", () => ({
  useCredentialTypes: () => queryResult({ data: [] }),
  useCreateCredential: () => ({ isPending: false, error: null }),
  useTestCredential: () => ({ isPending: false, error: null }),
  useRenameCredential: () => ({ isPending: false, error: null }),
  useCredentials: () => queryResult({ data: [] }),
  useCredentialOptions: (id: string | null, kind: string, parent: string) => options(id, kind, parent),
}));

const describeTpl: DescribeTemplate = (_nodeId, _path, raw) => ({ icon: "•", label: raw, source: null });
const props = { templates: [], describe: describeTpl, onChange: () => {} };

const send: BlockDefinition = {
  type: "telegram.send_message",
  version: 1,
  category: "action",
  title: "Отправить сообщение",
  description: "",
  credential_type: "telegram",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {
    type: "object",
    properties: {
      to: {
        type: "string",
        title: "Куда",
        default: "chat",
        oneOf: [
          { const: "chat", title: "В чат или канал" },
          { const: "person", title: "Лично человеку" },
        ],
      },
      chat_id: { type: "string", title: "ID чата", default: "", "x-show-if": { to: "chat" } },
      person: { type: "string", title: "Кому: @username или ID", default: "", "x-show-if": { to: "person" } },
    },
  },
  output_schema: {},
};

const deal: BlockDefinition = {
  type: "bitrix24.update_deal_stage",
  version: 1,
  category: "action",
  title: "Bitrix24: сменить стадию",
  description: "",
  credential_type: "bitrix24",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {
    type: "object",
    properties: {
      category_id: { type: "string", title: "Воронка", default: "0" },
      stage_id: {
        type: "string",
        title: "Новая стадия",
        "x-options": { kind: "bitrix24.stages", parent: "category_id" },
      },
    },
  },
  output_schema: {},
};

describe("поля блоков интеграций", () => {
  it("«Куда»: в чат — поле чата, лично — поле человека", () => {
    const chat = renderWithProviders(<BlockSettingsForm block={send} settings={{}} {...props} />);
    expect(chat.container.querySelector("#root_chat_id")).not.toBeNull();
    expect(chat.container.querySelector("#root_person")).toBeNull();
    chat.unmount();
    const person = renderWithProviders(<BlockSettingsForm block={send} settings={{ to: "person" }} {...props} />);
    expect(person.container.querySelector("#root_person")).not.toBeNull();
    expect(person.container.querySelector("#root_chat_id")).toBeNull();
  });

  it("стадия — список из сервиса по выбранным подключению и воронке", () => {
    renderWithProviders(
      <BlockSettingsForm
        block={deal}
        settings={{ credential_id: "cr1", category_id: "1", stage_id: "C1:NEW" }}
        {...props}
      />,
    );
    expect(options).toHaveBeenCalledWith("cr1", "bitrix24.stages", "1");
    expect(screen.getByDisplayValue("Новая заявка")).toBeInTheDocument();
  });

  it("без подключения — поле для ID и подсказка", () => {
    renderWithProviders(<BlockSettingsForm block={deal} settings={{}} {...props} />);
    expect(screen.getByText("Сначала выберите подключение — появится список")).toBeInTheDocument();
  });
});
