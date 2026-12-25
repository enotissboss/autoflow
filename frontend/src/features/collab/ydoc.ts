import * as Y from "yjs";
import type { Graph } from "../../api/types";

/**
 * Схема групповой автоматизации в документе Yjs. Раскладка та же, что на сервере
 * (backend/allautimize/application/collab/ydoc.py):
 * nodes: id → Y.Map {type, version, title, x, y, settings: Y.Map (текст — Y.Text, остальное — JSON)},
 * edges: id → JSON {source, source_port, target}, notes: id → Y.Map {text: Y.Text, x, y, w, h}.
 * Каждый блок, связь и заметка — свой ключ, поэтому правки разных блоков не конфликтуют.
 */

type GNode = Graph["nodes"][number];
type GEdge = Graph["edges"][number];
type GNote = NonNullable<Graph["notes"]>[number];

export const LOCAL = "local";

const byId = <T extends { id: string }>(items: T[] | undefined) => new Map((items ?? []).map((i) => [i.id, i]));

const plain = (v: unknown): unknown => (v instanceof Y.Text ? v.toString() : v instanceof Y.AbstractType ? v.toJSON() : v);

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Текст Y.Text → новый текст: меняем только середину между общим началом и концом. */
function setText(t: Y.Text, next: string) {
  const prev = t.toString();
  if (prev === next) return;
  let start = 0;
  while (start < prev.length && start < next.length && prev[start] === next[start]) start++;
  let end = 0;
  while (
    end < prev.length - start &&
    end < next.length - start &&
    prev[prev.length - 1 - end] === next[next.length - 1 - end]
  )
    end++;
  if (prev.length - start - end > 0) t.delete(start, prev.length - start - end);
  if (next.length - start - end > 0) t.insert(start, next.slice(start, next.length - end));
}

function setSetting(settings: Y.Map<unknown>, key: string, value: unknown) {
  const cur = settings.get(key);
  if (typeof value === "string") {
    if (cur instanceof Y.Text) setText(cur, value);
    else settings.set(key, new Y.Text(value));
  } else if (!same(plain(cur), value)) settings.set(key, value);
}

function newNode(n: GNode) {
  const m = new Y.Map<unknown>();
  m.set("type", n.type);
  m.set("version", n.version);
  m.set("title", n.title ?? null);
  m.set("x", n.ui.x);
  m.set("y", n.ui.y);
  const settings = new Y.Map<unknown>();
  for (const [k, v] of Object.entries(n.settings ?? {})) settings.set(k, typeof v === "string" ? new Y.Text(v) : v);
  m.set("settings", settings);
  return m;
}

function newNote(n: GNote) {
  const m = new Y.Map<unknown>();
  m.set("text", new Y.Text(n.text ?? ""));
  m.set("x", n.ui.x);
  m.set("y", n.ui.y);
  m.set("w", n.ui.w ?? null);
  m.set("h", n.ui.h ?? null);
  return m;
}

/** Записать в документ отличия next от prev (одной транзакцией, origin — свои правки). */
export function applyGraph(doc: Y.Doc, prev: Graph, next: Graph, origin: unknown = LOCAL) {
  const nodes = doc.getMap<Y.Map<unknown>>("nodes");
  const edges = doc.getMap<unknown>("edges");
  const notes = doc.getMap<Y.Map<unknown>>("notes");
  doc.transact(() => {
    const pn = byId(prev.nodes);
    const nn = byId(next.nodes);
    for (const id of pn.keys()) if (!nn.has(id)) nodes.delete(id);
    for (const [id, n] of nn) {
      const m = nodes.get(id);
      const p = pn.get(id);
      if (!m || !p) {
        nodes.set(id, newNode(n));
        continue;
      }
      if (n.type !== p.type) m.set("type", n.type);
      if (n.version !== p.version) m.set("version", n.version);
      if ((n.title ?? null) !== (p.title ?? null)) m.set("title", n.title ?? null);
      if (n.ui.x !== p.ui.x) m.set("x", n.ui.x);
      if (n.ui.y !== p.ui.y) m.set("y", n.ui.y);
      const settings = m.get("settings") as Y.Map<unknown>;
      const ps = p.settings ?? {};
      const ns = n.settings ?? {};
      for (const k of Object.keys(ps)) if (!(k in ns)) settings.delete(k);
      for (const [k, v] of Object.entries(ns)) if (!same(ps[k], v)) setSetting(settings, k, v);
    }
    const pe = byId(prev.edges);
    const ne = byId(next.edges);
    for (const id of pe.keys()) if (!ne.has(id)) edges.delete(id);
    for (const [id, e] of ne) {
      const value = { source: e.source, source_port: e.source_port ?? "out", target: e.target };
      if (!same(plain(edges.get(id)), value)) edges.set(id, value);
    }
    const pt = byId(prev.notes);
    const nt = byId(next.notes);
    for (const id of pt.keys()) if (!nt.has(id)) notes.delete(id);
    for (const [id, n] of nt) {
      const m = notes.get(id);
      const p = pt.get(id);
      if (!m || !p) {
        notes.set(id, newNote(n));
        continue;
      }
      if ((n.text ?? "") !== (p.text ?? "")) setText(m.get("text") as Y.Text, n.text ?? "");
      for (const k of ["x", "y", "w", "h"] as const)
        if ((n.ui[k] ?? null) !== (p.ui[k] ?? null)) m.set(k, n.ui[k] ?? null);
    }
  }, origin);
}

const num = (v: unknown) => (typeof v === "number" ? v : 0);

/** Схема из документа. Связь к блоку, удалённому другим одновременно, отбрасывается. */
export function docToGraph(doc: Y.Doc): Graph {
  const nodes: GNode[] = [];
  doc.getMap<Y.Map<unknown>>("nodes").forEach((m, id) => {
    if (!(m instanceof Y.Map)) return;
    const settings: Record<string, unknown> = {};
    const s = m.get("settings");
    if (s instanceof Y.Map) s.forEach((v, k) => (settings[k] = plain(v)));
    const node: GNode = {
      id,
      type: String(m.get("type") ?? ""),
      version: num(m.get("version")) || 1,
      ui: { x: num(m.get("x")), y: num(m.get("y")) },
      settings,
    };
    const title = m.get("title");
    if (typeof title === "string" && title) node.title = title;
    nodes.push(node);
  });
  nodes.sort((a, b) => (a.id < b.id ? -1 : 1));
  const ids = new Set(nodes.map((n) => n.id));
  const edges: GEdge[] = [];
  doc.getMap<unknown>("edges").forEach((v, id) => {
    const e = plain(v) as { source?: string; source_port?: string; target?: string } | null;
    if (e && e.source && e.target && ids.has(e.source) && ids.has(e.target))
      edges.push({ id, source: e.source, source_port: e.source_port ?? "out", target: e.target });
  });
  edges.sort((a, b) => (a.id < b.id ? -1 : 1));
  const notes: GNote[] = [];
  doc.getMap<Y.Map<unknown>>("notes").forEach((m, id) => {
    if (!(m instanceof Y.Map)) return;
    const ui: GNote["ui"] = { x: num(m.get("x")), y: num(m.get("y")) };
    if (typeof m.get("w") === "number") ui.w = m.get("w") as number;
    if (typeof m.get("h") === "number") ui.h = m.get("h") as number;
    notes.push({ id, text: plain(m.get("text")) as string, ui });
  });
  notes.sort((a, b) => (a.id < b.id ? -1 : 1));
  return { schema_version: 1, nodes, edges, ...(notes.length ? { notes } : {}) };
}

/** Схема в каноническом виде (порядок по id) — чтобы сравнивать без ложных отличий. */
export function canonical(g: Graph): string {
  const sort = <T extends { id: string }>(xs: T[] | undefined) => [...(xs ?? [])].sort((a, b) => (a.id < b.id ? -1 : 1));
  return JSON.stringify({
    nodes: sort(g.nodes).map((n) => ({ ...n, title: n.title || undefined, settings: n.settings ?? {} })),
    edges: sort(g.edges).map((e) => ({ ...e, source_port: e.source_port ?? "out" })),
    notes: sort(g.notes),
  });
}
