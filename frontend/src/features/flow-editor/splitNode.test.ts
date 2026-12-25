import type { Edge } from "@xyflow/react";
import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { buildCatalog } from "./blockCatalog";
import { summaryOf } from "./blockMeta";
import type { BlockFlowNode } from "./graphConvert";
import { applySplit, splitKind } from "./splitNode";

const def = (type: string, version = 1) =>
  ({
    type,
    version,
    category: "condition",
    title: type,
    ports: [],
    settings_schema: {},
    output_schema: {},
  }) as unknown as BlockDefinition;
const blocks = buildCatalog([
  def("telegram.message_received", 2),
  def("telegram.message_received", 3),
  def("condition.text"),
  def("condition.message_content"),
  def("condition.text_contains"),
  def("telegram.send_message"),
]);

const node = (
  id: string,
  blockType: string,
  version: number,
  settings: Record<string, unknown>,
  y = 0,
): BlockFlowNode => ({
  id,
  type: "block",
  position: { x: 0, y },
  data: { blockType, version, settings },
});

let n = 10;
const ids = { node: () => `n${n++}`, edge: () => `e${n++}` };

describe("разделение триггера v2", () => {
  const trigger = node("n1", "telegram.message_received", 2, {
    credential_id: "c1",
    chat_ids: [-100],
    content: "photo",
    condition: "contains",
    text: "SOS",
    case_sensitive: false,
  });
  const send = node("n2", "telegram.send_message", 1, { text: "{{ n1.text }}" }, 150);
  const edges: Edge[] = [{ id: "e1", source: "n1", target: "n2", sourceHandle: "default" }];

  it("кнопка только у триггера с фильтрами", () => {
    expect(splitKind(trigger, blocks)).toBe("trigger");
    expect(
      splitKind(node("n1", "telegram.message_received", 2, { content: "any", condition: "none" }), blocks),
    ).toBeNull();
    expect(splitKind(node("n3", "condition.text_contains", 1, {}), blocks)).toBe("replace_text");
  });

  it("v3 без фильтров, под ним «Что в сообщении» и «Сравнить текст», связи — от «Да»", () => {
    const r = applySplit("n1", [trigger, send], edges, blocks, ids)!;
    const t = r.nodes.find((x) => x.id === "n1")!;
    expect(t.data.version).toBe(3);
    expect(t.data.settings).toEqual({ credential_id: "c1", chat_ids: [-100], exclude_chat_ids: [] });
    const [content, text] = r.nodes.filter((x) => x.data.blockType.startsWith("condition."));
    expect(content.data.settings).toMatchObject({ expected: "photo", photo: "{{ n1.photo.file_id }}" });
    expect(text.data.settings).toMatchObject({
      value: "{{ n1.text }}",
      operator: "contains",
      expected: "SOS",
    });
    expect(r.edges).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ source: "n1", target: content.id, sourceHandle: "default" }),
        expect.objectContaining({ source: content.id, target: text.id, sourceHandle: "true" }),
        expect.objectContaining({ id: "e1", source: text.id, target: "n2", sourceHandle: "true" }),
      ]),
    );
    // Блок ниже триггера сдвинут, чтобы условия встали между.
    expect(r.nodes.find((x) => x.id === "n2")!.position.y).toBe(450);
  });

  it("«Текст содержит» → «Сравнить текст» с теми же настройками", () => {
    const old = node("n3", "condition.text_contains", 1, {
      value: "{{ n1.text }}",
      contains: "да",
      case_sensitive: true,
    });
    const r = applySplit("n3", [old], [], blocks, ids)!;
    expect(r.nodes[0].data).toMatchObject({
      blockType: "condition.text",
      version: 1,
      settings: { value: "{{ n1.text }}", operator: "contains", expected: "да", case_sensitive: true },
    });
  });
});

describe("сводки условий", () => {
  const chip = () => "Текст сообщения";
  it("на блоке — что и как сравнивается", () => {
    expect(
      summaryOf("condition.text", { value: "{{ n1.text }}", operator: "contains", expected: "SOS" }, chip),
    ).toBe("Текст сообщения: содержит «SOS», без регистра");
    expect(summaryOf("condition.message_content", { expected: "photo" }, chip)).toBe("Есть фото?");
    expect(summaryOf("condition.number", { value: "100", operator: "gt", number: "50" }, chip)).toBe(
      "100 > 50",
    );
    expect(
      summaryOf("condition.time", { start: "09:00", end: "18:00", weekdays: [1, 2, 3, 4, 5] }, chip),
    ).toBe("Пн–Пт, 09:00–18:00");
  });
});
