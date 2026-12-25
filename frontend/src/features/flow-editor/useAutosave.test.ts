import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/errors";
import type { Draft, DraftUpdate, Graph } from "../../api/types";
import { structureKey } from "./graphConvert";
import { isRealConflict, useAutosave } from "./useAutosave";

const save = vi.fn<(body: DraftUpdate) => Promise<Draft>>();
const fetchDraft = vi.fn<() => Promise<Draft>>();
vi.mock("../../api/queries/automations", () => ({
  useSaveDraft: () => ({ mutateAsync: save }),
  useFetchDraft: () => fetchDraft,
}));

const g = (x: number, text = "hi"): Graph => ({
  schema_version: 1,
  nodes: [{ id: "n1", type: "a", version: 1, settings: { text }, ui: { x, y: 0 } }],
  edges: [],
});
const draft = (graph: Graph, revision: number) => ({ graph, revision }) as Draft;
const conflict = () => new ApiError(409, { code: "draft_conflict", message: "conflict" });

/** Редактор открыт с черновиком ревизии 1, потом схема меняется на `next`; ждём автосохранение. */
async function editTo(next: Graph) {
  const hook = renderHook(({ graph }) => useAutosave("a1", draft(g(0), 1), graph), {
    initialProps: { graph: g(0) },
  });
  hook.rerender({ graph: next });
  await act(() => vi.advanceTimersByTimeAsync(2000));
  return hook;
}

beforeEach(() => {
  vi.useFakeTimers();
  save.mockReset();
  fetchDraft.mockReset();
});
afterEach(() => vi.useRealTimers());

describe("isRealConflict", () => {
  const base = structureKey(g(0));
  it("на сервере только сдвинули блоки — не конфликт", () => {
    expect(isRealConflict(structureKey(g(99)), base, structureKey(g(0, "bye")))).toBe(false);
  });
  it("на сервере то же, что у нас сейчас, — не конфликт", () => {
    expect(isRealConflict(structureKey(g(5, "bye")), base, structureKey(g(0, "bye")))).toBe(false);
  });
  it("на сервере другая правка — конфликт", () => {
    expect(isRealConflict(structureKey(g(0, "other")), base, structureKey(g(0, "bye")))).toBe(true);
  });
});

describe("useAutosave при 409", () => {
  it("сохраняет без конфликта и запоминает новую ревизию", async () => {
    save.mockResolvedValueOnce(draft(g(0, "bye"), 2));
    const { result } = await editTo(g(0, "bye"));
    expect(save).toHaveBeenCalledWith({ graph: g(0, "bye"), base_revision: 1 });
    expect(result.current.state).toBe("saved");
  });

  it("на сервере сдвинуты блоки — молча берёт ревизию и сохраняет снова", async () => {
    save.mockRejectedValueOnce(conflict()).mockResolvedValueOnce(draft(g(0, "bye"), 6));
    fetchDraft.mockResolvedValueOnce(draft(g(42), 5));
    const { result } = await editTo(g(0, "bye"));
    expect(save).toHaveBeenLastCalledWith({ graph: g(0, "bye"), base_revision: 5 });
    expect(result.current.state).toBe("saved");
  });

  it("на сервере такая же схема — молча берёт ревизию", async () => {
    save.mockRejectedValueOnce(conflict()).mockResolvedValueOnce(draft(g(0, "bye"), 4));
    fetchDraft.mockResolvedValueOnce(draft(g(7, "bye"), 3));
    const { result } = await editTo(g(0, "bye"));
    expect(save).toHaveBeenCalledTimes(2);
    expect(result.current.state).toBe("saved");
  });

  it("на сервере другая правка — конфликт", async () => {
    save.mockRejectedValueOnce(conflict());
    fetchDraft.mockResolvedValueOnce(draft(g(0, "other"), 3));
    const { result } = await editTo(g(0, "bye"));
    expect(save).toHaveBeenCalledTimes(1);
    expect(result.current.state).toBe("conflict");
  });

  it("после конфликта («Не сейчас») правки не сохраняются и конфликт не повторяется", async () => {
    save.mockRejectedValueOnce(conflict());
    fetchDraft.mockResolvedValueOnce(draft(g(0, "other"), 3));
    const hook = await editTo(g(0, "bye"));
    hook.rerender({ graph: g(0, "bye again") });
    await act(() => vi.advanceTimersByTimeAsync(5000));
    let ok = true;
    await act(async () => {
      ok = await hook.result.current.flush();
    });
    expect(ok).toBe(false);
    expect(save).toHaveBeenCalledTimes(1);
    expect(fetchDraft).toHaveBeenCalledTimes(1);
    expect(hook.result.current.state).toBe("conflict");
  });

  it("сдвиг блоков сохраняется, но не показывается как изменение", async () => {
    let resolve!: (d: Draft) => void;
    save.mockReturnValueOnce(new Promise((r) => (resolve = r)));
    const { result } = await editTo(g(30));
    expect(save).toHaveBeenCalledTimes(1);
    expect(result.current.state).toBe("saved");
    await act(async () => resolve(draft(g(30), 2)));
  });
});
