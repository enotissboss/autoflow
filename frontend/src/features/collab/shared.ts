import * as Y from "yjs";
import type { Graph } from "../../api/types";
import { fromB64, toB64, type CollabClient, type Peer } from "./client";
import { applyGraph, canonical, docToGraph, LOCAL } from "./ydoc";

type Hooks = {
  /** Схема изменилась не моими руками (другой участник, отмена, первая синхронизация). */
  onRemote: (graph: Graph) => void;
  /** Блок, который я правлю, удалил другой участник. */
  onDeletedMine?: (node: Graph["nodes"][number], by: string) => void;
  /** Изменились стеки отмены. */
  onHistory?: (canUndo: boolean, canRedo: boolean) => void;
};

/**
 * Черновик групповой автоматизации в Yjs: свои правки уходят на сервер, чужие сливаются.
 *
 * Ctrl+Z отменяет только свои правки (Y.UndoManager отслеживает origin LOCAL). Без связи правки
 * копятся в документе: после переподключения обмен векторами состояния досылает их.
 */
export class SharedDraft {
  readonly doc = new Y.Doc();
  readonly undo: Y.UndoManager;
  synced = false;
  /** Последняя схема документа (то, с чем сравниваем правки редактора). */
  graph: Graph | null = null;
  /** Когда в последний раз пришла чужая правка (предупреждение при публикации). */
  lastRemoteAt = 0;
  private client: CollabClient | null = null;
  editing: string | null = null;

  constructor(private hooks: Hooks) {
    const roots = [this.doc.getMap("nodes"), this.doc.getMap("edges"), this.doc.getMap("notes")];
    this.undo = new Y.UndoManager(roots, { trackedOrigins: new Set([LOCAL]), captureTimeout: 600 });
    const history = () => this.hooks.onHistory?.(this.undo.undoStack.length > 0, this.undo.redoStack.length > 0);
    this.undo.on("stack-item-added", history);
    this.undo.on("stack-item-popped", history);
    this.doc.on("update", (update: Uint8Array, origin: unknown) => {
      // Своё (правка или отмена) — на сервер; чужое пришло с сервера.
      if (origin === LOCAL || origin === this.undo) this.client?.send({ t: "update", u: toB64(update) });
    });
    this.doc.getMap("nodes").observe((event, txn) => {
      if (txn.origin === LOCAL || !this.graph || !this.editing) return;
      const change = event.changes.keys.get(this.editing);
      if (change?.action !== "delete") return;
      const node = this.graph.nodes.find((n) => n.id === this.editing);
      const by = (txn.origin as Peer | null)?.name;
      if (node && by) this.hooks.onDeletedMine?.(node, by);
    });
    this.doc.on("afterTransaction", (txn: Y.Transaction) => {
      if (txn.origin === LOCAL || !this.synced) return;
      if (txn.origin !== this.undo) this.lastRemoteAt = Date.now();
      this.graph = docToGraph(this.doc);
      this.hooks.onRemote(this.graph);
    });
  }

  attach(client: CollabClient | null) {
    this.client = client;
  }

  /** Подключились (или вернулась связь): попросить недостающее. */
  online() {
    this.client?.send({ t: "sync", sv: toB64(Y.encodeStateVector(this.doc)) });
  }

  /** Ответ сервера на sync: его недостающее нам и его вектор — досылаем ему своё. */
  sync(update: Uint8Array, serverSv: string) {
    const first = !this.synced;
    this.synced = true;
    Y.applyUpdate(this.doc, update, "server");
    if (first) {
      this.graph = docToGraph(this.doc);
      this.hooks.onRemote(this.graph);
    }
    const mine = Y.encodeStateAsUpdate(this.doc, fromB64(serverSv));
    if (mine.length > 2) this.client?.send({ t: "update", u: toB64(mine) });
  }

  remote(update: Uint8Array, by: Peer | undefined) {
    Y.applyUpdate(this.doc, update, by ?? "server");
  }

  /** Правка в редакторе: записать отличия в документ. */
  local(next: Graph) {
    if (!this.synced || !this.graph || canonical(next) === canonical(this.graph)) return;
    applyGraph(this.doc, this.graph, next, LOCAL);
    this.graph = docToGraph(this.doc);
  }

  /** «Вернуть» блок, удалённый другим. */
  restore(node: Graph["nodes"][number]) {
    if (!this.graph) return;
    applyGraph(this.doc, this.graph, { ...this.graph, nodes: [...this.graph.nodes, node] }, LOCAL);
    this.graph = docToGraph(this.doc);
    this.hooks.onRemote(this.graph);
  }

  destroy() {
    this.undo.destroy();
    this.doc.destroy();
  }
}
