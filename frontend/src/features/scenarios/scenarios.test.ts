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
    ["credential_id", "content", "only_text", "albums"],
    {
      type: "object",
      properties: {
        message: obj(["date", "text"]),
        text: { type: "string" },
        photo: obj(["file_id"]),
        has_photo: { type: "boolean" },
        photos: { type: "array" },
      },
    },
    "trigger",
  ),
  block("schedule.daily", ["times", "timezone"], obj(["date"]), "trigger"),
  block("schedule.interval", ["every", "unit", "timezone"], obj(["date"]), "trigger"),
  block(
    "google_sheets.read_range",
    ["credential_id", "spreadsheet", "range", "header_row"],
    obj(["rows", "row_count"]),
  ),
  block(
    "crypto.balance",
    ["tronscan_credential_id", "etherscan_credential_id", "rows", "address_field", "asset", "asset_field"],
    obj(["items", "count", "error_count"]),
  ),
  block("transform.filter_list", ["items", "field", "operator", "value", "value_field"], obj(["items", "count"])),
  block("list.changes", ["items", "key_field", "watch_field", "first_run"], obj(["new", "new_count"])),
  block("condition.number", ["value", "operator", "number", "number_to"], obj(["matched"])),
  block("condition.boolean", ["value"], obj(["matched"])),
  block(
    "transform.format_list",
    ["items", "template", "separator", "header", "footer", "empty_text"],
    obj(["text", "count"]),
  ),
  block(
    "telegram.ask_each",
    ["credential_id", "items", "chat_id", "text", "buttons", "timeout_minutes"],
    obj(["answers", "answered_count", "total"]),
  ),
  block(
    "telegram.ask_buttons",
    ["credential_id", "chat_id", "text", "buttons", "timeout_minutes", "remind_times", "remind_minutes"],
    obj(["button"]),
  ),
  block(
    "ai.read_photo",
    ["credential_id", "photos", "instruction", "fields"],
    obj(["field_1", "field_2", "field_3"]),
  ),
  block("data.math", ["a", "operation", "b"], obj(["result"])),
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
      // Шаблоны берут данные только у предыдущих блоков; {{ item.… }} — элемент списка
      // в блоках «… по списку», не узел (как в validateGraph и на бэкенде).
      const upstream = upstreamNodeIds(n.id, edges);
      for (const r of templateRefs(n.data.settings))
        if (/^n\d+$/.test(r.nodeId)) expect(upstream).toContain(r.nodeId);
    }
  });

  it("ветки сложных сценариев — рядом, а не друг на друге", () => {
    for (const s of SCENARIOS) {
      const graph = s.build(catalog)!;
      const places = graph.nodes.map((n) => `${n.ui.x}:${n.ui.y}`);
      expect(new Set(places).size).toBe(places.length);
    }
  });

  it("нет нужного блока — сценарий не предлагается", () => {
    expect(SCENARIOS[0].build(buildCatalog([]))).toBeNull();
  });
});
