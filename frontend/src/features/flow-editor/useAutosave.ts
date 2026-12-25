import { useCallback, useEffect, useRef, useState } from "react";
import { isApiError } from "../../api/errors";
import { useFetchDraft, useSaveDraft } from "../../api/queries/automations";
import type { Draft, Graph } from "../../api/types";
import { structureKey } from "./graphConvert";

export type SaveState = "saved" | "dirty" | "saving" | "error" | "conflict";

const DEBOUNCE_MS = 1500;

/**
 * Автосохранение черновика: PUT /draft { graph, base_revision } через ~1,5 с после изменения.
 * Новая revision из ответа запоминается для следующего сохранения.
 * 409 → берём черновик с сервера: если его суть (без положений блоков) совпадает с тем, от чего мы
 * отталкивались, или с тем, что у нас сейчас, — молча берём его ревизию и сохраняем снова.
 * Иначе — состояние conflict, дальше не сохраняем, пока пользователь не обновит схему.
 */
/** enabled = false — черновик сохраняет не он (совместная правка групповой автоматизации на Yjs). */
export function useAutosave(automationId: string, initial: Draft, graph: Graph, enabled = true) {
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;
  const { mutateAsync } = useSaveDraft(automationId);
  const fetchDraft = useFetchDraft(automationId);
  const json = JSON.stringify(graph);
  const latest = useRef({ graph, json });
  latest.current = { graph, json };
  const revision = useRef(initial.revision);
  const savedJson = useRef(JSON.stringify(initial.graph));
  // Сохранённая «суть» схемы: если отличаются только положения блоков, сохраняем молча.
  const savedStructure = useRef(structureKey(initial.graph));
  const inFlight = useRef<Promise<unknown> | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const [state, setState] = useState<SaveState>("saved");
  const stateRef = useRef(state);
  stateRef.current = state;

  const flush = useCallback(async (): Promise<boolean> => {
    clearTimeout(timer.current);
    if (!enabledRef.current) return true;
    if (stateRef.current === "conflict") return false;
    while (inFlight.current) await inFlight.current;
    const { graph: g, json: j } = latest.current;
    if (j === savedJson.current) {
      setState("saved");
      return true;
    }
    setState("saving");
    const save = async () => {
      try {
        return await mutateAsync({ graph: g, base_revision: revision.current });
      } catch (e) {
        if (!(isApiError(e) && e.status === 409)) throw e;
        const server = await fetchDraft();
        if (isRealConflict(structureKey(server.graph), savedStructure.current, structureKey(g))) throw e;
        revision.current = server.revision;
        return await mutateAsync({ graph: g, base_revision: revision.current });
      }
    };
    const p = save();
    inFlight.current = p.catch(() => undefined).finally(() => (inFlight.current = null));
    try {
      const draft = await p;
      revision.current = draft.revision;
      savedJson.current = j;
      savedStructure.current = structureKey(g);
      if (latest.current.json === j) setState("saved");
      else {
        setState("dirty");
        timer.current = setTimeout(flush, DEBOUNCE_MS);
      }
      return true;
    } catch (e) {
      setState(isApiError(e) && e.status === 409 ? "conflict" : "error");
      return false;
    }
  }, [mutateAsync, fetchDraft]);

  useEffect(() => {
    if (!enabledRef.current || json === savedJson.current || stateRef.current === "conflict") return;
    setState((s) => (s === "saving" ? s : "dirty"));
    timer.current = setTimeout(flush, DEBOUNCE_MS);
    return () => clearTimeout(timer.current);
  }, [json, flush]);

  // Несохранённые изменения — предупредить при закрытии вкладки.
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (enabledRef.current && structureKey(latest.current.graph) !== savedStructure.current) e.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, []);

  // Сдвиг блоков сохраняется, но не показывается как «Есть изменения…».
  const onlyMoved =
    (state === "dirty" || state === "saving") && structureKey(graph) === savedStructure.current;
  return { state: onlyMoved ? ("saved" as SaveState) : state, flush };
}

/**
 * Настоящий ли конфликт при 409. Ключи — structureKey (без положений блоков):
 * сервер совпадает с нашей последней сохранённой схемой (там двигали блоки или сохранили то же самое)
 * или с текущей (правки одинаковые) — расхождения нет.
 */
export function isRealConflict(server: string, base: string, local: string): boolean {
  return server !== base && server !== local;
}
