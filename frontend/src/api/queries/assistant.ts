import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../client";
import { ApiError } from "../errors";
import type { AssistantMessage, AssistantProposal, Graph } from "../types";

const historyKey = (automationId: string) => ["assistant", automationId];

/** Свой чат «Помощи ИИ» об автоматизации (30 дней). */
export function useAssistantHistory(automationId: string, enabled: boolean) {
  return useQuery({
    queryKey: historyKey(automationId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/automations/{automation_id}/assistant/history", {
          params: { path: { automation_id: automationId } },
        }),
      ),
    enabled,
  });
}

export function useClearAssistant(automationId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.DELETE("/api/v1/automations/{automation_id}/assistant/history", {
          params: { path: { automation_id: automationId } },
        }),
      ),
    onSuccess: () => qc.setQueryData(historyKey(automationId), []),
  });
}

export type AssistantEvent =
  | { type: "delta"; text: string }
  | { type: "graph"; proposal: AssistantProposal }
  | { type: "done"; message: AssistantMessage }
  | { type: "error"; text: string };

export type AskAssistant = {
  automationId: string;
  message: string;
  credentialId?: string | null;
  model?: string | null;
  graph: Graph;
  files: File[];
  signal?: AbortSignal;
  onEvent: (event: AssistantEvent) => void;
};

/** Разобрать один блок SSE («event: …\ndata: …»). */
export function parseSseBlock(block: string): AssistantEvent | null {
  let name = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
  }
  if (!data.length) return null;
  let value: unknown;
  try {
    value = JSON.parse(data.join("\n"));
  } catch {
    return null;
  }
  if (name === "delta") return { type: "delta", text: String(value) };
  if (name === "graph") return { type: "graph", proposal: value as AssistantProposal };
  if (name === "done") return { type: "done", message: value as AssistantMessage };
  if (name === "error") return { type: "error", text: String(value) };
  return null;
}

/**
 * Спросить ИИ. Ответ идёт потоком SSE: openapi-fetch его не читает, поэтому обычный fetch.
 * Ошибки до начала потока (404/422/429, нет сети) — throw ApiError.
 */
export async function askAssistant(req: AskAssistant): Promise<void> {
  const form = new FormData();
  form.set("message", req.message);
  if (req.credentialId) form.set("credential_id", req.credentialId);
  if (req.model) form.set("model", req.model);
  form.set("graph", JSON.stringify(req.graph));
  for (const f of req.files) form.append("files", f, f.name);
  let res: Response;
  try {
    res = await fetch(`/api/v1/automations/${req.automationId}/assistant`, {
      method: "POST",
      body: form,
      credentials: "include",
      signal: req.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") return;
    throw ApiError.network();
  }
  if (!res.ok || !res.body) {
    const body = await res.json().catch(() => null);
    throw ApiError.fromResponse(res, body);
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value.replace(/\r\n/g, "\n");
      let cut = buffer.indexOf("\n\n");
      while (cut >= 0) {
        const event = parseSseBlock(buffer.slice(0, cut));
        buffer = buffer.slice(cut + 2);
        if (event) req.onEvent(event);
        cut = buffer.indexOf("\n\n");
      }
    }
  } catch (e) {
    if ((e as Error).name === "AbortError") return;
    req.onEvent({ type: "error", text: "Связь оборвалась — спросите ещё раз" });
  }
}
