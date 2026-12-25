import { describe, expect, it } from "vitest";
import * as Y from "yjs";
import type { Graph } from "../../api/types";
import { toB64 } from "./client";
import { SharedDraft } from "./shared";
import { applyGraph, canonical, docToGraph, LOCAL } from "./ydoc";

const base: Graph = {
  schema_version: 1,
  nodes: [
    { id: "n1", type: "telegram.send_message", version: 1, ui: { x: 0, y: 0 }, settings: { text: "привет", n: 3 } },
    { id: "n2", type: "data.random", version: 1, ui: { x: 0, y: 100 }, settings: {} },
  ],
  edges: [{ id: "e1", source: "n1", source_port: "out", target: "n2" }],
};

const empty: Graph = { schema_version: 1, nodes: [], edges: [] };

function docOf(g: Graph) {
  const doc = new Y.Doc();
  applyGraph(doc, empty, g);
  return doc;
}

function clone(doc: Y.Doc) {
  const copy = new Y.Doc();
  Y.applyUpdate(copy, Y.encodeStateAsUpdate(doc));
  return copy;
}

const sync = (a: Y.Doc, b: Y.Doc) => {
  Y.applyUpdate(a, Y.encodeStateAsUpdate(b, Y.encodeStateVector(a)));
  Y.applyUpdate(b, Y.encodeStateAsUpdate(a, Y.encodeStateVector(b)));
};

describe("Yjs-черновик", () => {
  it("схема → документ → схема без потерь", () => {
    expect(canonical(docToGraph(docOf(base)))).toBe(canonical(base));
  });

  it("правки разных блоков и одного текста сливаются", () => {
    const a = docOf(base);
    const b = clone(a);
    const ga = docToGraph(a);
    applyGraph(a, ga, { ...ga, nodes: ga.nodes.map((n) => (n.id === "n2" ? { ...n, ui: { x: 50, y: 100 } } : n)) });
    const gb = docToGraph(b);
    applyGraph(b, gb, {
      ...gb,
      nodes: gb.nodes.map((n) => (n.id === "n1" ? { ...n, settings: { ...n.settings, text: "привет, мир" } } : n)),
    });
    const gb2 = docToGraph(b);
    // Ещё одна правка того же текста у первого — посимвольное слияние.
    const ga2 = docToGraph(a);
    applyGraph(a, ga2, {
      ...ga2,
      nodes: ga2.nodes.map((n) => (n.id === "n1" ? { ...n, settings: { ...n.settings, text: "Ну привет" } } : n)),
    });
    expect(gb2.nodes[0].settings.text).toBe("привет, мир");
    sync(a, b);
    const merged = docToGraph(a);
    expect(merged.nodes.find((n) => n.id === "n2")!.ui.x).toBe(50);
    expect(merged.nodes.find((n) => n.id === "n1")!.settings.text).toBe("Ну привет, мир");
    expect(canonical(docToGraph(b))).toBe(canonical(merged));
  });

  it("связь к блоку, удалённому другим, отбрасывается", () => {
    const a = docOf(base);
    const b = clone(a);
    const ga = docToGraph(a);
    applyGraph(a, ga, { ...ga, nodes: ga.nodes.filter((n) => n.id !== "n2"), edges: [] });
    const gb = docToGraph(b);
    applyGraph(b, gb, { ...gb, edges: [...gb.edges, { id: "e2", source: "n1", source_port: "out", target: "n2" }] });
    sync(a, b);
    expect(docToGraph(a).edges).toEqual([]);
  });

  it("Ctrl+Z отменяет только свои правки", () => {
    const remote: Graph[] = [];
    const draft = new SharedDraft({ onRemote: (g) => remote.push(g) });
    const server = docOf(base);
    draft.sync(Y.encodeStateAsUpdate(server), toB64(Y.encodeStateVector(server)));
    const mine = draft.graph!;
    draft.local({ ...mine, nodes: mine.nodes.map((n) => (n.id === "n2" ? { ...n, ui: { x: 10, y: 100 } } : n)) });
    // Чужая правка: текст первого блока.
    const other = clone(draft.doc);
    const go = docToGraph(other);
    applyGraph(other, go, { ...go, nodes: go.nodes.map((n) => (n.id === "n1" ? { ...n, title: "Ответ" } : n)) }, "peer");
    draft.remote(Y.encodeStateAsUpdate(other, Y.encodeStateVector(draft.doc)), undefined);
    draft.undo.undo();
    const g = docToGraph(draft.doc);
    expect(g.nodes.find((n) => n.id === "n2")!.ui.x).toBe(0);
    expect(g.nodes.find((n) => n.id === "n1")!.title).toBe("Ответ");
    expect(remote.length).toBeGreaterThan(0);
    draft.destroy();
  });

  it("origin своих правок — LOCAL", () => {
    expect(LOCAL).toBe("local");
  });
});
