import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { buildCatalog } from "./blockCatalog";
import { edgeFlow, flowDescription, itemText, nodeTakes, templateRefs } from "./edgeLabels";
import { graphToFlow } from "./graphConvert";

const def = (type: string, title: string, output: object, category = "action"): BlockDefinition => ({
  type,
  version: 1,
  category: category as BlockDefinition["category"],
  title,
  description: "",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: {},
  output_schema: { type: "object", properties: output },
});

const catalog = buildCatalog([
  def(
    "telegram.message_received",
    "Сообщение в Telegram",
    {
      message: { type: "object", properties: { chat: { type: "object", properties: { id: {} } } } },
      text: {},
      photo: { type: "object", properties: { file_id: {}, width: {}, height: {} } },
    },
    "trigger",
  ),
  def("ai.ask", "Запрос к ИИ", { text: {}, tokens: {} }),
  def("telegram.send_photo", "Отправить фото в Telegram", { message_id: {} }),
]);

const flow = (n3: Record<string, unknown>) =>
  graphToFlow({
    schema_version: 1,
    nodes: [
      { id: "n1", type: "telegram.message_received", version: 1, settings: {}, ui: { x: 0, y: 0 } },
      { id: "n2", type: "ai.ask", version: 1, settings: { prompt: "{{ n1.text }}" }, ui: { x: 0, y: 0 } },
      { id: "n3", type: "telegram.send_photo", version: 1, settings: n3, ui: { x: 0, y: 0 } },
    ],
    edges: [
      { id: "e1", source: "n1", source_port: "default", target: "n2" },
      { id: "e2", source: "n2", source_port: "default", target: "n3" },
    ],
  });

describe("что идёт по связи", () => {
  it("то, что следующий блок берёт, — включая данные блоков до источника", () => {
    const { nodes, edges } = flow({
      chat_id: "{{ n1.message.chat.id }}",
      photo: "{{ n1.photo.file_id }}",
      caption: "{{ n2.text }} {{ n2.text }}",
    });
    const f = edgeFlow(edges[1], nodes, edges, catalog);
    expect(f.used).toBe(true);
    expect(f.items.map((i) => `${i.icon} ${i.label}`)).toEqual(["👥 ID чата", "📷 Фото", "✨ Ответ ИИ"]);
    expect(flowDescription(f)).toEqual([
      "ID чата, Фото из «Сообщение в Telegram»",
      "Ответ ИИ из «Запрос к ИИ»",
    ]);
  });

  it("следующий блок ничего не берёт — главное из выхода источника, приглушённо", () => {
    const { nodes, edges } = flow({});
    const f = edgeFlow(edges[1], nodes, edges, catalog);
    expect(f.used).toBe(false);
    expect(f.items.map((i) => i.label)).toEqual(["Ответ ИИ"]);
    const first = edgeFlow({ source: "n1", target: "n9" }, nodes, edges, catalog);
    expect(first.items.map((i) => i.label)).toEqual(["Фото", "Текст или подпись к фото"]);
  });

  it("на метке и в подсказке — только формат, без значений запусков", () => {
    const { nodes, edges } = flow({ photo: "{{ n1.photo.file_id }}", caption: "{{ n2.text }}" });
    const f = edgeFlow(edges[1], nodes, edges, catalog);
    expect(f.items.map(itemText)).toEqual(["Фото", "Ответ ИИ"]);
    expect(flowDescription(f)).toEqual(["Фото из «Сообщение в Telegram»", "Ответ ИИ из «Запрос к ИИ»"]);
  });

  it("берёт: на карточке блока", () => {
    const { nodes } = flow({ photo: "{{ n1.photo.file_id }}" });
    expect(nodeTakes(nodes[2], nodes, catalog).map((t) => t.label)).toEqual(["Фото"]);
    expect(templateRefs({ a: ["{{ n1.x }}", 3], b: { c: "{{n2.y}}" } })).toEqual([
      { nodeId: "n1", path: "x" },
      { nodeId: "n2", path: "y" },
    ]);
  });
});
