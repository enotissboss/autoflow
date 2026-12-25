import { describe, expect, it } from "vitest";
import { parseSseBlock } from "./assistant";

describe("parseSseBlock", () => {
  it("delta and error are strings", () => {
    expect(parseSseBlock('event: delta\ndata: "Привет"')).toEqual({ type: "delta", text: "Привет" });
    expect(parseSseBlock('event: error\ndata: "Нет денег"')).toEqual({ type: "error", text: "Нет денег" });
  });

  it("graph and done carry objects", () => {
    const g = parseSseBlock('event: graph\ndata: {"graph":{"nodes":[],"edges":[]},"issues":[]}');
    expect(g).toEqual({ type: "graph", proposal: { graph: { nodes: [], edges: [] }, issues: [] } });
    expect(parseSseBlock('event: done\ndata: {"id":1}')?.type).toBe("done");
  });

  it("skips comments, unknown events and broken data", () => {
    expect(parseSseBlock(": ping")).toBeNull();
    expect(parseSseBlock('event: other\ndata: "x"')).toBeNull();
    expect(parseSseBlock("event: delta\ndata: {broken")).toBeNull();
  });
});
