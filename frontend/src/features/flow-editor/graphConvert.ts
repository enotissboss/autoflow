import type { Edge, Node } from "@xyflow/react";
import type { Graph } from "../../api/types";

export type BlockNodeData = {
  blockType: string;
  version: number;
  settings: Record<string, unknown>;
  /** Название блока от пользователя; нет — название типа блока. */
  title?: string;
};
/** Блок схемы ("block") или заметка на холсте ("note": текст в settings.text, в Graph — notes). */
export type BlockFlowNode = Node<BlockNodeData, "block" | "note">;

export const NOTE_BLOCK_TYPE = "ui.note";
export const NOTE_SIZE = { width: 200, height: 120 };
export const isNote = (n: { type?: string }) => n.type === "note";

export const DEFAULT_PORT = "default";

/** Шаг, на который сдвигаются блоки, лежащие точно друг на друге, и копии при вставке. */
export const STACK_STEP = 40;

const posKey = (p: { x: number; y: number }) => `${Math.round(p.x)}:${Math.round(p.y)}`;

/**
 * Блоки в одной точке закрывают друг друга — нижний не найти. Каждый следующий блок
 * в занятой точке сдвигается по диагонали, пока точка не освободится.
 */
export function spreadStacked<T extends { position: { x: number; y: number } }>(nodes: T[]): T[] {
  const taken = new Set<string>();
  return nodes.map((n) => {
    let position = n.position;
    while (taken.has(posKey(position))) {
      position = { x: position.x + STACK_STEP, y: position.y + STACK_STEP };
    }
    taken.add(posKey(position));
    return position === n.position ? n : { ...n, position };
  });
}

/** Сдвиг вставки (кратный STACK_STEP, не меньше start), при котором копии не ложатся на блоки. */
export function freeOffset(
  copies: { position: { x: number; y: number } }[],
  existing: { position: { x: number; y: number } }[],
  start: number,
): number {
  const taken = new Set(existing.map((n) => posKey(n.position)));
  let offset = start;
  while (copies.some((n) => taken.has(posKey({ x: n.position.x + offset, y: n.position.y + offset })))) {
    offset += STACK_STEP;
  }
  return offset;
}

/** Graph (контракт) → узлы и связи React Flow. */
export function graphToFlow(graph: Graph): { nodes: BlockFlowNode[]; edges: Edge[] } {
  return {
    nodes: spreadStacked(
      graph.nodes.map((n): BlockFlowNode => ({
        id: n.id,
        type: "block",
        position: { x: n.ui.x, y: n.ui.y },
        data: {
          blockType: n.type,
          version: n.version,
          settings: n.settings ?? {},
          ...(n.title ? { title: n.title } : {}),
        },
      })),
    ).concat(
      (graph.notes ?? []).map(
        (n): BlockFlowNode => ({
          id: n.id,
          type: "note",
          position: { x: n.ui.x, y: n.ui.y },
          data: { blockType: NOTE_BLOCK_TYPE, version: 0, settings: { text: n.text } },
          width: n.ui.w ?? NOTE_SIZE.width,
          height: n.ui.h ?? NOTE_SIZE.height,
        }),
      ),
    ),
    edges: graph.edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      sourceHandle: e.source_port ?? DEFAULT_PORT,
    })),
  };
}

/**
 * Ключ «смысла» схемы: блоки, их настройки и связи — без положения на холсте.
 * Перетаскивание блока не меняет ключ и не считается изменением для публикации.
 */
export function structureKey(graph: Graph): string {
  const nodes = [...graph.nodes]
    .sort((a, b) => a.id.localeCompare(b.id))
    .map((n) => [n.id, n.type, n.version, sortKeys(n.settings ?? {}), n.title ?? ""]);
  const edges = [...graph.edges]
    .sort((a, b) => a.id.localeCompare(b.id))
    .map((e) => [e.id, e.source, e.source_port ?? DEFAULT_PORT, e.target]);
  return JSON.stringify([nodes, edges]);
}

/** Ключи объектов по алфавиту: Postgres (jsonb) отдаёт настройки в своём порядке ключей. */
function sortKeys(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(sortKeys);
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.keys(value)
        .sort()
        .map((k) => [k, sortKeys((value as Record<string, unknown>)[k])]),
    );
  return value;
}

/** Узлы и связи React Flow → Graph (контракт). Служебные поля React Flow отбрасываются. */
export function flowToGraph(nodes: BlockFlowNode[], edges: Edge[]): Graph {
  const notes = nodes.filter(isNote).map((n) => ({
    id: n.id,
    text: typeof n.data.settings.text === "string" ? n.data.settings.text : "",
    ui: {
      x: Math.round(n.position.x),
      y: Math.round(n.position.y),
      w: Math.round(n.width ?? n.measured?.width ?? NOTE_SIZE.width),
      h: Math.round(n.height ?? n.measured?.height ?? NOTE_SIZE.height),
    },
  }));
  return {
    schema_version: 1,
    nodes: nodes.filter((n) => !isNote(n)).map((n) => ({
      id: n.id,
      type: n.data.blockType,
      version: n.data.version,
      settings: n.data.settings,
      ui: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
      ...(n.data.title?.trim() ? { title: n.data.title.trim() } : {}),
    })),
    edges: edges.map((e) => ({
      id: e.id,
      source: e.source,
      source_port: e.sourceHandle ?? DEFAULT_PORT,
      target: e.target,
    })),
    // Заметок нет — поля нет: схема без заметок не меняется от открытия в редакторе.
    ...(notes.length ? { notes } : {}),
  };
}
