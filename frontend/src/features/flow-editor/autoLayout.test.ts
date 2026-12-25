import { describe, expect, it } from "vitest";
import type { Graph } from "../../api/types";
import { layoutGraph, layoutPositions } from "./autoLayout";

const node = (id: string, x = 0, y = 0) => ({ id, type: "t", version: 1, settings: {}, ui: { x, y } });
const edge = (id: string, source: string, target: string, port = "default") => ({
  id,
  source,
  source_port: port,
  target,
});

describe("autoLayout", () => {
  it("слои сверху вниз, ветки условия — в порядке выходов", () => {
    const p = layoutPositions(
      [{ id: "t" }, { id: "if" }, { id: "no" }, { id: "yes" }],
      [
        { source: "t", target: "if" },
        { source: "if", target: "yes", port: "true" },
        { source: "if", target: "no", port: "false" },
      ],
    );
    expect(p.get("t")!.y).toBeLessThan(p.get("if")!.y);
    expect(p.get("yes")!.y).toBe(p.get("no")!.y);
    expect(p.get("yes")!.x).toBeLessThan(p.get("no")!.x);
  });

  it("несколько триггеров — в первом ряду, без наложений", () => {
    const graph: Graph = {
      schema_version: 1,
      nodes: [node("a", 500, 900), node("b", 13, 7), node("c", 999, 0), node("d", 40, 40)],
      edges: [edge("e1", "a", "c"), edge("e2", "b", "c"), edge("e3", "c", "d")],
    };
    const out = layoutGraph(graph);
    const at = new Map(out.nodes.map((n) => [n.id, n.ui]));
    expect(at.get("a")!.y).toBe(at.get("b")!.y);
    expect(at.get("a")!.x).not.toBe(at.get("b")!.x);
    expect(at.get("c")!.y).toBeGreaterThan(at.get("a")!.y);
    expect(at.get("d")!.y).toBeGreaterThan(at.get("c")!.y);
    // Угол схемы остаётся на месте (по сетке 20).
    expect(Math.min(...out.nodes.map((n) => n.ui.x))).toBe(20);
    expect(Math.min(...out.nodes.map((n) => n.ui.y))).toBe(0);
  });
});
