import type { ApiErrorBody, FieldError } from "./types";

type Loc = FieldError["loc"];

/** Ошибка любого запроса к API. status = 0 — сеть недоступна. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: FieldError[];
  readonly retryAfter: number | null;

  constructor(status: number, body: Partial<ApiErrorBody> | null, retryAfter: number | null = null) {
    super(body?.message || defaultMessage(status));
    this.name = "ApiError";
    this.status = status;
    this.code = body?.code || defaultCode(status);
    this.requestId = body?.request_id || null;
    this.details = Array.isArray(body?.details) ? body.details : [];
    this.retryAfter = retryAfter;
  }

  static fromResponse(response: Response, body: unknown): ApiError {
    const retry = Number(response.headers.get("Retry-After"));
    return new ApiError(
      response.status,
      normalizeBody(body),
      Number.isFinite(retry) && retry > 0 ? retry : null,
    );
  }

  static network(): ApiError {
    return new ApiError(0, { code: "network_error", message: "Нет связи с сервером" });
  }

  get isServerError() {
    return this.status === 0 || this.status >= 500;
  }
}

/** Наш формат Error, либо problem+json от Prism / прокси — приводим к одному виду. */
function normalizeBody(body: unknown): Partial<ApiErrorBody> | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  if (typeof b.code === "string" && typeof b.message === "string") return b as Partial<ApiErrorBody>;
  const message = [b.title, b.detail].filter((v) => typeof v === "string").join(": ");
  return { message: message || undefined };
}

function defaultCode(status: number) {
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "validation_error";
  if (status === 429) return "rate_limited";
  return "internal_error";
}

function defaultMessage(status: number) {
  if (status === 404) return "Не найдено";
  if (status === 429) return "Слишком много попыток, подождите";
  return "Что-то пошло не так";
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

/** Текст для пользователя. Для 5xx и сетевых ошибок — с кодом запроса. */
export function userMessage(e: unknown): string {
  if (!isApiError(e)) return "Что-то пошло не так";
  if (e.status === 429) {
    return e.retryAfter
      ? `Слишком много попыток, подождите ${e.retryAfter} с`
      : "Слишком много попыток, подождите";
  }
  if (e.isServerError) return `Что-то пошло не так. Код: ${e.requestId ?? "—"}`;
  return e.message;
}

function startsWith(loc: Loc, prefix: Loc) {
  return prefix.every((p, i) => String(loc[i]) === String(p));
}

/**
 * Ошибки полей из details, у которых loc начинается с prefix.
 * Ключ — оставшийся путь через точку: fieldErrors(e, ["body"]) → { name: "Обязательное поле" }.
 */
export function fieldErrors(e: unknown, prefix: Loc = ["body"]): Record<string, string> {
  const out: Record<string, string> = {};
  if (!isApiError(e)) return out;
  for (const d of e.details) {
    if (!startsWith(d.loc, prefix)) continue;
    const key = d.loc.slice(prefix.length).join(".");
    if (key && !(key in out)) out[key] = d.msg;
  }
  return out;
}

/** Ошибки, которые не привязаны ни к одному полю из known (показать общим текстом). */
export function unmatchedErrors(e: unknown, prefix: Loc, known: string[]): string[] {
  const errs = fieldErrors(e, prefix);
  return Object.entries(errs)
    .filter(([k]) => !known.includes(k.split(".")[0]))
    .map(([, v]) => v);
}

export type GraphErrors = {
  nodes: Record<string, FieldError[]>;
  edges: Record<string, string[]>;
  graph: string[];
};

/** Раскладывает details по loc: ["nodes", id, ...] / ["edges", id] / ["graph"]. */
export function graphErrors(details: FieldError[]): GraphErrors {
  const res: GraphErrors = { nodes: {}, edges: {}, graph: [] };
  for (const d of details) {
    const [head, id] = d.loc;
    if (head === "nodes" && id !== undefined) (res.nodes[String(id)] ??= []).push(d);
    else if (head === "edges" && id !== undefined) (res.edges[String(id)] ??= []).push(d.msg);
    else res.graph.push(d.msg);
  }
  return res;
}
