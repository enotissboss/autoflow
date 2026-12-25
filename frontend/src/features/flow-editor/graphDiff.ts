import type { Graph } from "../../api/types";
import type { NodeMark } from "./EditorContext";

export type GraphDiff = {
  /** Пометки для блоков версии: changed — другие настройки, added — блока нет в текущей схеме. */
  versionMarks: Map<string, NodeMark>;
  changed: number;
  /** Блоки версии, которых нет в текущей схеме (вернутся при откате). */
  onlyInVersion: number;
  /** Блоки текущей схемы, которых нет в версии (пропадут при откате). */
  onlyInCurrent: number;
  edgesChanged: boolean;
  same: boolean;
};

const edgeKey = (e: Graph["edges"][number]) => `${e.source}:${e.source_port ?? "default"}>${e.target}`;

/** Чем версия отличается от текущей схемы (без учёта положения блоков). */
export function diffGraphs(version: Graph, current: Graph): GraphDiff {
  const cur = new Map(current.nodes.map((n) => [n.id, n]));
  const verIds = new Set(version.nodes.map((n) => n.id));
  const versionMarks = new Map<string, NodeMark>();
  let changed = 0;
  let onlyInVersion = 0;
  for (const n of version.nodes) {
    const c = cur.get(n.id);
    if (!c || c.type !== n.type) {
      versionMarks.set(n.id, "added");
      onlyInVersion++;
    } else if (
      c.version !== n.version ||
      JSON.stringify(c.settings ?? {}) !== JSON.stringify(n.settings ?? {})
    ) {
      versionMarks.set(n.id, "changed");
      changed++;
    }
  }
  const onlyInCurrent = current.nodes.filter((n) => !verIds.has(n.id)).length;
  const ve = new Set(version.edges.map(edgeKey));
  const ce = new Set(current.edges.map(edgeKey));
  const edgesChanged = ve.size !== ce.size || [...ve].some((k) => !ce.has(k));
  return {
    versionMarks,
    changed,
    onlyInVersion,
    onlyInCurrent,
    edgesChanged,
    same: changed === 0 && onlyInVersion === 0 && onlyInCurrent === 0 && !edgesChanged,
  };
}
