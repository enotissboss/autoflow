import type { BlockDefinition } from "../../api/types";
import type { BlockFlowNode } from "./graphConvert";
import { buildCatalog } from "./blockCatalog";
import { freeOffset, spreadStacked } from "./graphConvert";
import { createIdGenerator } from "./ids";
import { copySelection, nodeLabel, pasteClip } from "./selection";

const node = (id: string, blockType: string, settings = {}, selected = false): BlockFlowNode => ({
  id,
  type: "block",
  position: { x: 0, y: 0 },
  data: { blockType, version: 1, settings },
  selected,
});

const blocks = buildCatalog([
  { type: "telegram.send_message", version: 1, title: "Отправить сообщение" },
  { type: "telegram.message_received", version: 1, title: "Новое сообщение" },
] as unknown as BlockDefinition[]);

describe("nodeLabel", () => {
  it("название из каталога, при дублях — с номером", () => {
    const nodes = [
      node("n1", "telegram.message_received"),
      node("n2", "telegram.send_message"),
      node("n5", "telegram.send_message"),
    ];
    expect(nodeLabel("n1", nodes, blocks)).toBe("Новое сообщение");
    expect(nodeLabel("n2", nodes, blocks)).toBe("Отправить сообщение №1");
    expect(nodeLabel("n5", nodes, blocks)).toBe("Отправить сообщение №2");
  });

  it("неизвестный блок — по типу, неизвестный id — сам id", () => {
    const nodes = [node("n1", "x.unknown")];
    expect(nodeLabel("n1", nodes, blocks)).toBe("x.unknown");
    expect(nodeLabel("n9", nodes, blocks)).toBe("n9");
  });
});

describe("copy / paste", () => {
  it("копирует выделенное и связи внутри него, вставляет с новыми id и шаблонами", () => {
    const nodes = [
      node("n1", "telegram.message_received", {}, true),
      node("n2", "telegram.send_message", { text: "{{ n1.message.text }} и {{ n7.x }}" }, true),
      node("n3", "telegram.send_message"),
    ];
    const edges = [
      { id: "e1", source: "n1", target: "n2", sourceHandle: "default" },
      { id: "e2", source: "n2", target: "n3", sourceHandle: "default" },
    ];
    const clip = copySelection(nodes, edges)!;
    expect(clip.nodes.map((n) => n.id)).toEqual(["n1", "n2"]);
    expect(clip.edges.map((e) => e.id)).toEqual(["e1"]);

    const nodeIds = createIdGenerator("n", ["n1", "n2", "n3"]);
    const edgeIds = createIdGenerator("e", ["e1", "e2"]);
    const pasted = pasteClip(clip, nodeIds.next, edgeIds.next, 40);
    expect(pasted.nodes.map((n) => n.id)).toEqual(["n4", "n5"]);
    expect(pasted.nodes[0].position).toEqual({ x: 40, y: 40 });
    expect(pasted.nodes[1].data.settings).toEqual({ text: "{{ n4.message.text }} и {{ n7.x }}" });
    expect(pasted.edges).toEqual([{ id: "e3", source: "n4", target: "n5", sourceHandle: "default" }]);
    // Оригинал не изменился.
    expect(nodes[1].data.settings).toEqual({ text: "{{ n1.message.text }} и {{ n7.x }}" });
  });

  it("ничего не выделено — нечего копировать", () => {
    expect(copySelection([node("n1", "a")], [])).toBeNull();
  });
});

describe("блоки друг на друге", () => {
  const at = (x: number, y: number) => ({ position: { x, y } });

  it("при загрузке лежащие в одной точке раздвигаются", () => {
    const spread = spreadStacked([at(0, 0), at(0, 0), at(0, 0), at(100, 0)]);
    expect(spread.map((n) => n.position)).toEqual([
      { x: 0, y: 0 },
      { x: 40, y: 40 },
      { x: 80, y: 80 },
      { x: 100, y: 0 },
    ]);
  });

  it("второй дубль не ложится на первый", () => {
    expect(freeOffset([at(0, 0)], [at(0, 0)], 40)).toBe(40);
    expect(freeOffset([at(0, 0)], [at(0, 0), at(40, 40)], 40)).toBe(80);
  });
});
