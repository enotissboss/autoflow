import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { buildCatalog } from "./blockCatalog";
import { graphToFlow } from "./graphConvert";
import { humanizeNodeIds } from "./nodeNames";

const catalog = buildCatalog([
  {
    type: "telegram.message_received",
    version: 1,
    category: "trigger",
    title: "Сообщение в Telegram",
    description: "",
    ports: [],
    settings_schema: {},
    output_schema: {},
  } as BlockDefinition,
]);
const { nodes } = graphToFlow({
  schema_version: 1,
  nodes: [{ id: "n1", type: "telegram.message_received", version: 1, settings: {}, ui: { x: 0, y: 0 } }],
  edges: [],
});

describe("имена блоков вместо n5", () => {
  it("id и путь — названиями", () => {
    expect(humanizeNodeIds("Нет данных узла n1", nodes, catalog)).toBe(
      "Нет данных узла «Сообщение в Telegram»",
    );
    expect(humanizeNodeIds("Не найдено поле n1.message.text", nodes, catalog)).toBe(
      "Не найдено поле «Текст сообщения» из «Сообщение в Telegram»",
    );
  });

  it("незнакомый id — как есть", () => {
    expect(humanizeNodeIds("Нет данных узла n9", nodes, catalog)).toBe("Нет данных узла n9");
  });
});

describe("своё название блока", () => {
  const titled = graphToFlow({
    schema_version: 1,
    nodes: [
      {
        id: "n1",
        type: "telegram.message_received",
        version: 1,
        settings: {},
        ui: { x: 0, y: 0 },
        title: "Заявки из чата",
      },
    ],
    edges: [],
  }).nodes;

  it("в ошибке шага — название, без id в скобках", () => {
    expect(humanizeNodeIds("Шаг «Заявки из чата» (n1): нет бота", titled, catalog)).toBe(
      "Шаг «Заявки из чата»: нет бота",
    );
    expect(humanizeNodeIds("Нет данных узла n1", titled, catalog)).toBe("Нет данных узла «Заявки из чата»");
  });
});
