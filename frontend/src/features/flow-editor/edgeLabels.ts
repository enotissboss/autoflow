import type { Edge } from "@xyflow/react";
import { blockOf, type BlockCatalog } from "./blockCatalog";
import type { BlockFlowNode } from "./graphConvert";
import { nodeLabel } from "./selection";
import { schemaPaths, upstreamNodeIds } from "./templates";
import { fieldName } from "../data-chips/fieldNames";
import { parseTemplate } from "../data-chips/templateString";

/** Одно поле данных, которое идёт по связи. */
export type FlowItem = {
  nodeId: string;
  path: string;
  icon: string;
  label: string;
  /** Блок-источник по-русски. */
  source: string;
};

/**
 * Что идёт по связи: used — поля, которые следующий блок берёт (по шаблонам в настройках);
 * иначе главное из выхода предыдущего блока (показывается приглушённо). Только формат — названия полей,
 * без значений прошлых запусков.
 */
export type EdgeFlow = { used: boolean; items: FlowItem[] };

/** Главные поля выхода блока, если следующий блок ничего не берёт: по порядку важности. */
const MAIN_PATHS = [
  "photo.file_id",
  "text",
  "message.text",
  "emoji",
  "matched",
  "rows",
  "values",
  "updated_range",
  "message_id",
  "scheduled_at",
];
const MAIN_LIMIT = 2;

/** Пути шаблонов {{ id.path }} во всех строках настроек (и внутри списков). */
export function templateRefs(value: unknown): { nodeId: string; path: string }[] {
  if (typeof value === "string")
    return parseTemplate(value).flatMap((s) =>
      s.kind === "chip" && s.nodeId && s.path ? [{ nodeId: s.nodeId, path: s.path }] : [],
    );
  if (Array.isArray(value)) return value.flatMap(templateRefs);
  if (value && typeof value === "object") return Object.values(value).flatMap(templateRefs);
  return [];
}

function item(
  nodeId: string,
  path: string,
  nodes: BlockFlowNode[],
  blocks: BlockCatalog,
): FlowItem | null {
  const node = nodes.find((n) => n.id === nodeId);
  const def = node && blockOf(blocks, node.data.blockType, node.data.version);
  if (!def) return null;
  const name = fieldName(def.type, path, def.output_schema);
  return { nodeId, path, icon: name.icon, label: name.label, source: nodeLabel(nodeId, nodes, blocks) };
}

export function edgeFlow(
  edge: Pick<Edge, "source" | "target">,
  nodes: BlockFlowNode[],
  edges: Edge[],
  blocks: BlockCatalog,
): EdgeFlow {
  const target = nodes.find((n) => n.id === edge.target);
  // По связи идут данные её источника и всех блоков до него.
  const through = new Set([edge.source, ...upstreamNodeIds(edge.source, edges)]);
  const seen = new Set<string>();
  const used = templateRefs(target?.data.settings)
    .filter((r) => through.has(r.nodeId))
    .filter((r) => !seen.has(`${r.nodeId}.${r.path}`) && seen.add(`${r.nodeId}.${r.path}`))
    .flatMap((r) => item(r.nodeId, r.path, nodes, blocks) ?? []);
  if (used.length) return { used: true, items: used };

  const source = nodes.find((n) => n.id === edge.source);
  const def = source && blockOf(blocks, source.data.blockType, source.data.version);
  if (!def) return { used: false, items: [] };
  const paths = schemaPaths(def.output_schema as Parameters<typeof schemaPaths>[0]);
  const main = MAIN_PATHS.filter((p) => paths.includes(p)).slice(0, MAIN_LIMIT);
  return {
    used: false,
    items: main.flatMap((p) => item(edge.source, p, nodes, blocks) ?? []),
  };
}

/** Текст поля на метке — его название (формат), не значение. */
export function itemText(i: FlowItem): string {
  return i.label;
}

/** Полный список для подсказки: «Фото, ID чата из „Сообщение в Telegram“». */
export function flowDescription(flow: EdgeFlow): string[] {
  const bySource = new Map<string, FlowItem[]>();
  for (const i of flow.items) bySource.set(i.source, [...(bySource.get(i.source) ?? []), i]);
  return [...bySource].map(
    ([source, items]) =>
      `${items.map((i) => i.label).join(", ")} из «${source}»`,
  );
}

/** «берёт: 📷 Фото, 👥 ID чата» для карточки блока: что он использует из прошлых блоков. */
export function nodeTakes(node: BlockFlowNode, nodes: BlockFlowNode[], blocks: BlockCatalog): FlowItem[] {
  const seen = new Set<string>();
  return templateRefs(node.data.settings)
    .filter(
      (r) => r.nodeId !== node.id && !seen.has(`${r.nodeId}.${r.path}`) && seen.add(`${r.nodeId}.${r.path}`),
    )
    .flatMap((r) => item(r.nodeId, r.path, nodes, blocks) ?? []);
}
