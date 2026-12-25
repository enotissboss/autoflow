import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { buildCatalog } from "../flow-editor/blockCatalog";
import { templateRefs } from "../flow-editor/edgeLabels";
import { graphToFlow } from "../flow-editor/graphConvert";
import { upstreamNodeIds } from "../flow-editor/templates";
import { SCENARIOS } from "./scenarios";

const obj = (props: string[]) => ({
  type: "object",
  properties: Object.fromEntries(props.map((p) => [p, { type: "string" }])),
});
const block = (
  type: string,
  settings: string[],
  output: Record<string, unknown>,
  category = "action",
): BlockDefinition => ({
  type,
  version: 2,
  category: category as BlockDefinition["category"],
  title: type,
  description: "",
  ports:
    type === "condition.text_contains"
      ? [
          { id: "true", title: "Да" },
          { id: "false", title: "Нет" },
        ]
      : [],
  settings_schema: obj(settings),
  output_schema: output,
});

const catalog = buildCatalog([
  block(
    "telegram.message_received",
    ["credential_id", "content", "only_text"],
    {
      type: "object",
      properties: { message: obj(["date", "text"]), text: { type: "string" }, photo: obj(["file_id"]) },
    },
    "trigger",
  ),
  block("schedule.daily", ["times", "timezone"], obj(["date"]), "trigger"),
  block("ai.ask", ["credential_id", "model", "system", "prompt"], obj(["text"])),
  block(
    "telegram.send_message",
    ["credential_id", "chat_id", "text", "reply_to_trigger"],
    obj(["message_id"]),
  ),
  block(
    "google_sheets.append_row",
    ["credential_id", "spreadsheet", "sheet", "values"],
    obj(["updated_range"]),
  ),
  block("condition.text_contains", ["value", "contains"], obj(["matched"])),
]);

describe("готовые сценарии", () => {
  it.each(SCENARIOS.map((s) => [s.title, s] as const))("«%s» собирается из каталога", (_, s) => {
    const graph = s.build(catalog);
    expect(graph).not.toBeNull();
    const { nodes, edges } = graphToFlow(graph!);
    const ids = new Set(graph!.nodes.map((n) => n.id));
    for (const e of graph!.edges) expect(ids.has(e.source) && ids.has(e.target)).toBe(true);
    for (const n of nodes) {
      // Только поля из settings_schema блока.
      const known = Object.keys(catalog.get(n.data.blockType)!.settings_schema.properties as object);
      for (const k of Object.keys(n.data.settings)) expect(known).toContain(k);
      // Шаблоны берут данные только у предыдущих блоков.
      const upstream = upstreamNodeIds(n.id, edges);
      for (const r of templateRefs(n.data.settings)) expect(upstream).toContain(r.nodeId);
    }
  });

  it("нет нужного блока — сценарий не предлагается", () => {
    expect(SCENARIOS[0].build(buildCatalog([]))).toBeNull();
  });
});
