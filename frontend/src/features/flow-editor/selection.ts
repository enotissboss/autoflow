import type { Edge } from "@xyflow/react";
import type { BlockFlowNode } from "./graphConvert";
import { blockOf, type BlockCatalog } from "./blockCatalog";

/**
 * Имя блока для людей: название из каталога, а при нескольких одинаковых — с номером
 * («Отправить сообщение №2»). id (n3) нужен только для шаблонов {{ n3.… }}.
 */
export function nodeLabel(nodeId: string, nodes: BlockFlowNode[], blocks: BlockCatalog) {
  const node = nodes.find((n) => n.id === nodeId);
  if (!node) return nodeId;
  if (node.data.title?.trim()) return node.data.title.trim();
  const title = blockOf(blocks, node.data.blockType, node.data.version)?.title ?? node.data.blockType;
  const same = nodes.filter((n) => n.data.blockType === node.data.blockType);
  return same.length > 1 ? `${title} №${same.indexOf(node) + 1}` : title;
}

/** Скопированные блоки и связи между ними. */
export type Clip = { nodes: BlockFlowNode[]; edges: Edge[] };

/** Выделенные блоки и связи, у которых оба конца среди них. null — ничего не выделено. */
export function copySelection(nodes: BlockFlowNode[], edges: Edge[]): Clip | null {
  const picked = nodes.filter((n) => n.selected);
  if (picked.length === 0) return null;
  const ids = new Set(picked.map((n) => n.id));
  return {
    nodes: picked.map((n) => ({
      id: n.id,
      type: n.type,
      position: { ...n.position },
      data: { ...n.data, settings: structuredCloneJson(n.data.settings) },
    })),
    edges: edges
      .filter((e) => ids.has(e.source) && ids.has(e.target))
      .map((e) => ({ id: e.id, source: e.source, target: e.target, sourceHandle: e.sourceHandle })),
  };
}

/**
 * Копии блоков с новыми id, сдвинутые на offset, и связи между ними.
 * Шаблоны {{ n3.… }} внутри скопированных блоков переводятся на новые id.
 */
export function pasteClip(
  clip: Clip,
  nextNodeId: () => string,
  nextEdgeId: () => string,
  offset: number,
): Clip {
  const ids = new Map(clip.nodes.map((n) => [n.id, nextNodeId()]));
  const remap = (settings: Record<string, unknown>) =>
    JSON.parse(
      JSON.stringify(settings).replace(/\{\{\s*(n\d+)\./g, (m, id: string) =>
        ids.has(id) ? m.replace(id, ids.get(id)!) : m,
      ),
    ) as Record<string, unknown>;
  return {
    nodes: clip.nodes.map((n) => ({
      ...n,
      id: ids.get(n.id)!,
      position: { x: n.position.x + offset, y: n.position.y + offset },
      data: { ...n.data, settings: remap(n.data.settings) },
      selected: true,
    })),
    edges: clip.edges.map((e) => ({
      ...e,
      id: nextEdgeId(),
      source: ids.get(e.source)!,
      target: ids.get(e.target)!,
    })),
  };
}

function structuredCloneJson<T>(v: T): T {
  return JSON.parse(JSON.stringify(v ?? {})) as T;
}
