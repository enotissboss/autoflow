import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { buildCatalog } from "./blockCatalog";
import { graphToFlow } from "./graphConvert";
import {
  autofillSettings,
  describeTemplateFor,
  schemaPaths,
  settingKind,
  templateOptions,
  upstreamNodeIds,
} from "./templates";
import { sampleFromSchema } from "./sample";

const trigger: BlockDefinition = {
  type: "t",
  version: 1,
  category: "trigger",
  title: "Триггер",
  description: "",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {},
  output_schema: {
    type: "object",
    properties: {
      message: {
        type: "object",
        properties: {
          text: { type: "string" },
          chat: { type: "object", properties: { id: { type: "integer" } } },
        },
      },
    },
  },
};

describe("шаблоны «Вставить данные»", () => {
  it("строит пути по output_schema", () => {
    expect(schemaPaths(trigger.output_schema)).toEqual(["message.text", "message.chat.id"]);
  });

  it("берёт поля только предыдущих узлов", () => {
    const { nodes, edges } = graphToFlow({
      schema_version: 1,
      nodes: [
        { id: "n1", type: "t", version: 1, settings: {}, ui: { x: 0, y: 0 } },
        { id: "n2", type: "act", version: 1, settings: {}, ui: { x: 0, y: 0 } },
        { id: "n3", type: "act", version: 1, settings: {}, ui: { x: 0, y: 0 } },
      ],
      edges: [
        { id: "e1", source: "n1", source_port: "default", target: "n2" },
        { id: "e2", source: "n2", source_port: "default", target: "n3" },
      ],
    });
    expect(upstreamNodeIds("n3", edges)).toEqual(["n1", "n2"]);
    expect(upstreamNodeIds("n1", edges)).toEqual([]);
    const opts = templateOptions("n2", nodes, edges, buildCatalog([trigger]));
    expect(opts.map((o) => o.value)).toEqual(["{{ n1.message.text }}", "{{ n1.message.chat.id }}"]);
  });

  it("предзаполняет trigger_payload по схеме", () => {
    expect(sampleFromSchema(trigger.output_schema)).toEqual({ message: { text: "", chat: { id: 0 } } });
  });
});

const photoTrigger: BlockDefinition = {
  type: "telegram.message_received",
  version: 2,
  category: "trigger",
  title: "Сообщение в Telegram",
  description: "",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {},
  output_schema: {
    type: "object",
    properties: {
      message: {
        type: "object",
        properties: {
          text: { type: "string" },
          chat: { type: "object", properties: { id: { type: "integer" } } },
        },
      },
      photo: {
        type: "object",
        properties: { file_id: { type: "string" }, file_unique_id: { type: "string" } },
      },
    },
  },
};

const sendPhoto: BlockDefinition = {
  type: "telegram.send_photo",
  version: 1,
  category: "action",
  title: "Отправить фото в Telegram",
  description: "",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {
    type: "object",
    required: ["chat_id", "photo"],
    properties: {
      chat_id: { type: "string", title: "ID чата" },
      photo: { type: "string", title: "Фото (file_id)" },
      caption: { type: "string", title: "Подпись" },
    },
  },
  output_schema: { type: "object", properties: { message_id: { type: "integer" } } },
};

const photoFlow = (settings: Record<string, unknown> = {}) =>
  graphToFlow({
    schema_version: 1,
    nodes: [
      { id: "n1", type: "telegram.message_received", version: 2, settings: {}, ui: { x: 0, y: 0 } },
      { id: "n2", type: "telegram.send_photo", version: 1, settings, ui: { x: 0, y: 0 } },
    ],
    edges: [{ id: "e1", source: "n1", source_port: "default", target: "n2" }],
  });

describe("данные из прошлых блоков", () => {
  const catalog = buildCatalog([photoTrigger, sendPhoto]);

  it("подписывает варианты по-русски, группа — название блока", () => {
    const { nodes, edges } = photoFlow();
    const opts = templateOptions("n2", nodes, edges, catalog);
    const photo = opts.find((o) => o.path === "photo.file_id")!;
    expect(photo).toMatchObject({
      label: "Фото",
      icon: "📷",
      group: "Сообщение в Telegram",
      kind: "file",
      value: "{{ n1.photo.file_id }}",
    });
    expect(opts.find((o) => o.path === "message.chat.id")!.kind).toBe("chat");
    expect(opts.find((o) => o.path === "photo.file_unique_id")!.kind).toBeNull();
    expect(photo.sample).toBeUndefined();
  });

  it("берёт пример значения из тестового запуска", () => {
    const { nodes, edges } = photoFlow();
    const opts = templateOptions("n2", nodes, edges, catalog, {
      n1: { message: { text: "Привет", chat: { id: -100 } }, photo: { file_id: "" } },
    });
    expect(opts.find((o) => o.path === "message.text")!.sample).toBe("Привет");
    expect(opts.find((o) => o.path === "message.chat.id")!.sample).toBe("-100");
    // Пустое значение примером не показываем.
    expect(opts.find((o) => o.path === "photo.file_id")!.sample).toBeUndefined();
  });

  it("описывает чип: блок по названию, неизвестный — сырым путём", () => {
    const { nodes } = photoFlow();
    const describe = describeTemplateFor(nodes, catalog);
    expect(describe("n1", "photo.file_id", "{{ n1.photo.file_id }}")).toMatchObject({
      label: "Фото",
      source: "Сообщение в Telegram",
    });
    expect(describe("n9", "text", "{{ n9.text }}")).toMatchObject({ label: "n9.text", source: null });
    expect(describe(null, null, "{{ n5.photo[-1] }}").label).toBe("n5.photo[-1]");
  });

  it("определяет тип поля настроек", () => {
    expect(settingKind("photo", { title: "Фото (file_id)" })).toBe("file");
    expect(settingKind("photo_file_id")).toBe("file");
    expect(settingKind("chat_id")).toBe("chat");
    expect(settingKind("text")).toBeNull();
  });

  it("подставляет единственный подходящий вариант в пустые обязательные поля фото и чата", () => {
    const { nodes, edges } = photoFlow({ caption: "" });
    expect(autofillSettings("n2", nodes, edges, catalog)).toEqual({
      caption: "",
      chat_id: "{{ n1.message.chat.id }}",
      photo: "{{ n1.photo.file_id }}",
    });
  });

  it("не трогает заполненные поля и текст", () => {
    const { nodes, edges } = photoFlow({ chat_id: "123", photo: "{{ n1.photo.file_id }}" });
    expect(autofillSettings("n2", nodes, edges, catalog)).toBeNull();
  });

  it("после слияния двух триггеров данные одного не подставляет и не предлагает", () => {
    const { nodes, edges } = graphToFlow({
      schema_version: 1,
      nodes: [
        { id: "n1", type: "telegram.message_received", version: 2, settings: {}, ui: { x: 0, y: 0 } },
        { id: "n3", type: "telegram.message_received", version: 2, settings: {}, ui: { x: 0, y: 0 } },
        { id: "n2", type: "telegram.send_photo", version: 1, settings: {}, ui: { x: 0, y: 0 } },
      ],
      edges: [
        { id: "e1", source: "n1", source_port: "default", target: "n2" },
        { id: "e2", source: "n3", source_port: "default", target: "n2" },
      ],
    });
    expect(templateOptions("n2", nodes, edges, catalog)).toEqual([]);
    expect(autofillSettings("n2", nodes, edges, catalog)).toBeNull();
  });
});
