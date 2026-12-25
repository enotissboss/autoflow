import { useEffect, useMemo, useReducer, useRef } from "react";
import { CollabClient, type CollabEvents, type CollabStatus, type Peer } from "./client";

export type RemoteMark = { color: string; names: string[]; editing: string | null };

export type Collab = {
  client: CollabClient | null;
  status: CollabStatus;
  me: Peer | null;
  peers: Peer[];
  /** Блок → кто его выделил (рамка цвета) и кто правит его настройки. */
  marks: Map<string, RemoteMark>;
};

/**
 * Комната групповой автоматизации: кто в редакторе, их курсоры и выделения.
 * Для личных автоматизаций (enabled = false) ничего не подключает.
 */
export function useCollab(automationId: string, enabled: boolean, events: Omit<CollabEvents, "onState"> = {}): Collab {
  const [, rerender] = useReducer((n: number) => n + 1, 0);
  const handlers = useRef(events);
  handlers.current = events;
  const clientRef = useRef<CollabClient | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const client = new CollabClient(automationId, {
      onState: rerender,
      onSync: (u, sv) => handlers.current.onSync?.(u, sv),
      onUpdate: (u, by) => handlers.current.onUpdate?.(u, by),
      onOnline: () => handlers.current.onOnline?.(),
      onPublished: (by, v) => handlers.current.onPublished?.(by, v),
      onKick: (r) => handlers.current.onKick?.(r),
      onReadonly: () => handlers.current.onReadonly?.(),
    });
    clientRef.current = client;
    rerender();
    return () => {
      client.close();
      clientRef.current = null;
    };
  }, [automationId, enabled]);

  const client = clientRef.current;
  const peers = client ? [...client.peers.values()] : [];
  const marksKey = peers.map((p) => `${p.sid}:${p.selection.join(",")}:${p.editing}`).join("|");
  const marks = useMemo(() => {
    const result = new Map<string, RemoteMark>();
    for (const p of peers) {
      const ids = new Set([...p.selection, ...(p.editing ? [p.editing] : [])]);
      for (const id of ids) {
        const mark = result.get(id) ?? { color: p.color, names: [], editing: null };
        mark.names.push(p.name);
        if (p.editing === id) mark.editing = p.name;
        result.set(id, mark);
      }
    }
    return result;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [marksKey]);

  return { client, status: client?.status ?? "closed", me: client?.me ?? null, peers, marks };
}
