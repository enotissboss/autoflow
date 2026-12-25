import { describe, expect, it } from "vitest";
import type { Graph } from "../../api/types";
import { flowToGraph, graphToFlow, structureKey } from "./graphConvert";
import { createIdGenerator } from "./ids";

const graph: Graph = {
  schema_version: 1,
  nodes: [
    {
      id: "n1",
      type: "telegram.message_received",
      version: 1,
      settings: { credential_id: "c1", only_text: true },
      ui: { x: 120, y: 80 },
    },
    {
      id: "n2",
      type: "condition.text_contains",
      version: 1,
      settings: { value: "{{ n1.message.text }}" },
      ui: { x: 120, y: 240 },
    },
    { id: "n3", type: "google_sheets.append_row", version: 1, settings: {}, ui: { x: 120, y: 400 } },
  ],
  edges: [
    { id: "e1", source: "n1", source_port: "default", target: "n2" },
    { id: "e2", source: "n2", source_port: "true", target: "n3" },
  ],
};

describe("React Flow ⇄ Graph", () => {
  it("туда и обратно даёт ту же схему", () => {
    const { nodes, edges } = graphToFlow(graph);
    expect(flowToGraph(nodes, edges)).toEqual(graph);
  });

  it("порт выхода сохраняется в source_port", () => {
    const { edges } = graphToFlow(graph);
    expect(edges[1].sourceHandle).toBe("true");
  });

  it("служебные поля React Flow не попадают в Graph, координаты округляются", () => {
    const { nodes, edges } = graphToFlow(graph);
    nodes[0] = {
      ...nodes[0],
      selected: true,
      dragging: true,
      measured: { width: 180, height: 50 },
      position: { x: 10.6, y: 20.2 },
    };
    edges[0] = { ...edges[0], selected: true, sourceHandle: null };
    const g = flowToGraph(nodes, edges);
    expect(g.nodes[0]).toEqual({ ...graph.nodes[0], ui: { x: 11, y: 20 } });
    expect(g.edges[0]).toEqual({ id: "e1", source: "n1", source_port: "default", target: "n2" });
  });
});

describe("генерация id", () => {
  it("продолжает после максимального и не переиспользует удалённые", () => {
    const ids = createIdGenerator("n", ["n1", "n2", "n7", "custom"]);
    expect(ids.next()).toBe("n8");
    expect(ids.next()).toBe("n9");
    ids.observe(["n3"]);
    expect(ids.next()).toBe("n10");
  });
});

describe("structureKey", () => {
  const g = (x: number, text = "hi"): Graph => ({
    schema_version: 1,
    nodes: [
      { id: "n2", type: "b", version: 1, settings: { text }, ui: { x, y: 0 } },
      { id: "n1", type: "a", version: 1, settings: {}, ui: { x: 0, y: 0 } },
    ],
    edges: [{ id: "e1", source: "n1", source_port: "default", target: "n2" }],
  });

  it("сдвиг блоков и порядок не меняют ключ", () => {
    const moved = g(500);
    moved.nodes.reverse();
    expect(structureKey(moved)).toBe(structureKey(g(0)));
  });

  it("порядок ключей в настройках не меняет ключ (jsonb переставляет их)", () => {
    const a = g(0);
    a.nodes[0].settings = { text: "hi", chat: { b: 1, a: 2 } };
    const b = g(0);
    b.nodes[0].settings = { chat: { a: 2, b: 1 }, text: "hi" };
    expect(structureKey(a)).toBe(structureKey(b));
  });

  it("правка настроек или связей меняет ключ", () => {
    expect(structureKey(g(0, "bye"))).not.toBe(structureKey(g(0)));
    const noEdge = { ...g(0), edges: [] };
    expect(structureKey(noEdge)).not.toBe(structureKey(g(0)));
  });
});

describe("название блока", () => {
  it("переживает Graph → flow → Graph; пустое не сохраняется; входит в ключ публикации", () => {
    const graph = {
      schema_version: 1 as const,
      nodes: [
        { id: "n1", type: "t", version: 1, settings: {}, ui: { x: 0, y: 0 }, title: "Мой бот" },
        { id: "n2", type: "t", version: 1, settings: {}, ui: { x: 0, y: 100 } },
      ],
      edges: [],
    };
    const { nodes, edges } = graphToFlow(graph);
    expect(nodes[0].data.title).toBe("Мой бот");
    expect(nodes[1].data).not.toHaveProperty("title");
    expect(flowToGraph(nodes, edges)).toEqual(graph);
    const renamed = flowToGraph(
      nodes.map((n) => (n.id === "n2" ? { ...n, data: { ...n.data, title: "  " } } : n)),
      edges,
    );
    expect(renamed.nodes[1]).not.toHaveProperty("title");
    expect(
      structureKey({ ...graph, nodes: [{ ...graph.nodes[0], title: "Другое" }, graph.nodes[1]] }),
    ).not.toBe(structureKey(graph));
  });
});

describe("заметки на холсте", () => {
  const withNotes: Graph = {
    schema_version: 1,
    nodes: [{ id: "n1", type: "a", version: 1, settings: {}, ui: { x: 0, y: 0 } }],
    edges: [],
    notes: [{ id: "note1", text: "Не забыть про выходные", ui: { x: 10, y: 20, w: 240, h: 100 } }],
  };

  it("туда и обратно; заметка — отдельный тип узла и не попадает в nodes", () => {
    const { nodes, edges } = graphToFlow(withNotes);
    expect(nodes.map((n) => n.type)).toEqual(["block", "note"]);
    expect(flowToGraph(nodes, edges)).toEqual(withNotes);
  });

  it("без заметок поля notes нет, заметки не меняют смысл схемы", () => {
    const { nodes, edges } = graphToFlow({ ...withNotes, notes: undefined });
    expect("notes" in flowToGraph(nodes, edges)).toBe(false);
    expect(structureKey(withNotes)).toBe(structureKey({ ...withNotes, notes: [] }));
  });
});
