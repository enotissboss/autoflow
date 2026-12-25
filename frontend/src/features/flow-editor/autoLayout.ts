import type { Graph } from "../../api/types";

/**
 * Автораскладка схемы сверху вниз без пересечений (ТЗ «удобство», этап 6): кнопка «Выровнять»
 * и схема от «Помощи ИИ». Схемы — без циклов, поэтому хватает раскладки слоями: слой — самый
 * длинный путь от триггера, порядок в слое — по средним позициям родителей (несколько проходов),
 * ветки условия — в порядке выходов. Заметки не двигаются.
 */

export type LayoutNode = { id: string; width?: number; height?: number };
export type LayoutEdge = { source: string; target: string; port?: string | null };

const GAP_X = 40;
const GAP_Y = 80;
const DEFAULT_W = 220;
const DEFAULT_H = 64;
const GRID = 20;
const snap = (v: number) => Math.round(v / GRID) * GRID;

/** Новые позиции блоков: левый верхний угол раскладки — там же, где был у схемы. */
export function layoutPositions(
  nodes: LayoutNode[],
  edges: LayoutEdge[],
  origin = { x: 0, y: 0 },
): Map<string, { x: number; y: number }> {
  const ids = new Set(nodes.map((n) => n.id));
  const links = edges.filter((e) => ids.has(e.source) && ids.has(e.target) && e.source !== e.target);
  const parents = new Map(nodes.map((n) => [n.id, [] as LayoutEdge[]]));
  const children = new Map(nodes.map((n) => [n.id, [] as LayoutEdge[]]));
  for (const e of links) {
    parents.get(e.target)!.push(e);
    children.get(e.source)!.push(e);
  }

  // Слои: самый длинный путь от узлов без входов (Kahn); узлы цикла — в последний слой.
  const layer = new Map<string, number>();
  const degree = new Map(nodes.map((n) => [n.id, parents.get(n.id)!.length]));
  const queue = nodes.filter((n) => degree.get(n.id) === 0).map((n) => n.id);
  for (const id of queue) layer.set(id, 0);
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i];
    for (const e of children.get(id)!) {
      layer.set(e.target, Math.max(layer.get(e.target) ?? 0, layer.get(id)! + 1));
      degree.set(e.target, degree.get(e.target)! - 1);
      if (degree.get(e.target) === 0) queue.push(e.target);
    }
  }
  const deepest = Math.max(0, ...layer.values());
  for (const n of nodes) if (!layer.has(n.id)) layer.set(n.id, deepest + 1);

  const layers: string[][] = [];
  for (const n of nodes) (layers[layer.get(n.id)!] ??= []).push(n.id);
  const rows = layers.filter(Boolean);

  // Порядок в слоях: средняя позиция соседей, выход условия добавляет небольшой сдвиг.
  const order = new Map<string, number>();
  const renumber = () => rows.forEach((row) => row.forEach((id, i) => order.set(id, i)));
  renumber();
  const portShift = (e: LayoutEdge) => {
    const siblings = children.get(e.source)!.map((c) => c.port ?? "default");
    const ports = [...new Set(siblings)];
    return ports.length > 1 ? (ports.indexOf(e.port ?? "default") - (ports.length - 1) / 2) * 0.3 : 0;
  };
  const sweep = (down: boolean) => {
    const seq = down ? rows.slice(1) : rows.slice(0, -1).reverse();
    for (const row of seq) {
      const score = new Map(
        row.map((id) => {
          const near = down
            ? parents.get(id)!.map((e) => order.get(e.source)! + portShift(e))
            : children.get(id)!.map((e) => order.get(e.target)! - portShift(e));
          return [id, near.length ? near.reduce((a, b) => a + b, 0) / near.length : order.get(id)!];
        }),
      );
      row.sort((a, b) => score.get(a)! - score.get(b)! || order.get(a)! - order.get(b)!);
      row.forEach((id, i) => order.set(id, i));
    }
  };
  for (let i = 0; i < 4; i++) {
    sweep(true);
    sweep(false);
  }
  sweep(true);

  // Координаты: слои по центру самой широкой строки.
  const size = new Map(nodes.map((n) => [n.id, { w: n.width ?? DEFAULT_W, h: n.height ?? DEFAULT_H }]));
  const rowWidth = (row: string[]) =>
    row.reduce((s, id) => s + size.get(id)!.w, 0) + GAP_X * (row.length - 1);
  const widest = Math.max(...rows.map(rowWidth));
  const positions = new Map<string, { x: number; y: number }>();
  let y = origin.y;
  for (const row of rows) {
    let x = origin.x + (widest - rowWidth(row)) / 2;
    for (const id of row) {
      positions.set(id, { x: snap(x), y: snap(y) });
      x += size.get(id)!.w + GAP_X;
    }
    y += Math.max(...row.map((id) => size.get(id)!.h)) + GAP_Y;
  }
  return positions;
}

/** Схема с разложенными блоками (для схемы от ИИ: её координаты не используются). */
export function layoutGraph(graph: Graph): Graph {
  if (graph.nodes.length === 0) return graph;
  const xs = graph.nodes.map((n) => n.ui?.x ?? 0);
  const ys = graph.nodes.map((n) => n.ui?.y ?? 0);
  const positions = layoutPositions(
    graph.nodes.map((n) => ({ id: n.id })),
    graph.edges.map((e) => ({ source: e.source, target: e.target, port: e.source_port })),
    { x: snap(Math.min(...xs)), y: snap(Math.min(...ys)) },
  );
  return {
    ...graph,
    nodes: graph.nodes.map((n) => ({ ...n, ui: { ...n.ui, ...positions.get(n.id)! } })),
  };
}
