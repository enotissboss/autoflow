import type { Graph } from "../../api/types";
import { diffGraphs } from "./graphDiff";

const node = (id: string, settings: Record<string, unknown> = {}, x = 0) => ({
  id,
  type: "t",
  version: 1,
  settings,
  ui: { x, y: 0 },
});
const graph = (nodes: Graph["nodes"], edges: [string, string][] = []): Graph => ({
  schema_version: 1,
  nodes,
  edges: edges.map(([s, t], i) => ({ id: `e${i}`, source: s, source_port: "default", target: t })),
});

describe("diffGraphs", () => {
  it("одинаковые схемы (сдвиг блоков не в счёт)", () => {
    const d = diffGraphs(graph([node("n1", {}, 0)]), graph([node("n1", {}, 300)]));
    expect(d.same).toBe(true);
    expect(d.versionMarks.size).toBe(0);
  });

  it("изменённые, вернувшиеся и пропадающие блоки, связи", () => {
    const version = graph([node("n1", { a: 1 }), node("n2"), node("n3")], [["n1", "n2"]]);
    const current = graph([node("n1", { a: 2 }), node("n2"), node("n4")], [["n1", "n4"]]);
    const d = diffGraphs(version, current);
    expect(Object.fromEntries(d.versionMarks)).toEqual({ n1: "changed", n3: "added" });
    expect(d).toMatchObject({
      changed: 1,
      onlyInVersion: 1,
      onlyInCurrent: 1,
      edgesChanged: true,
      same: false,
    });
  });
});
