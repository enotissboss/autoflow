import { describe, expect, it } from "vitest";
import { ApiError, fieldErrors, graphErrors, unmatchedErrors, userMessage } from "./errors";

const res = (status: number, headers: Record<string, string> = {}) => new Response(null, { status, headers });

describe("ApiError", () => {
  it("разбирает наш формат Error", () => {
    const e = ApiError.fromResponse(res(409), { code: "conflict", message: "Изменено", request_id: "r1" });
    expect(e.status).toBe(409);
    expect(e.code).toBe("conflict");
    expect(e.message).toBe("Изменено");
    expect(e.requestId).toBe("r1");
  });

  it("понимает problem+json от Prism", () => {
    const e = ApiError.fromResponse(res(422), { title: "Invalid request", detail: "body must have name" });
    expect(e.code).toBe("validation_error");
    expect(e.message).toContain("Invalid request");
  });

  it("читает Retry-After для 429", () => {
    const e = ApiError.fromResponse(res(429, { "Retry-After": "30" }), {
      code: "rate_limited",
      message: "x",
      request_id: "r",
    });
    expect(e.retryAfter).toBe(30);
    expect(userMessage(e)).toBe("Слишком много попыток, подождите 30 с");
  });

  it("для 5xx и сети показывает код запроса", () => {
    const e = ApiError.fromResponse(res(500), {
      code: "internal_error",
      message: "boom",
      request_id: "req-42",
    });
    expect(userMessage(e)).toBe("Что-то пошло не так. Код: req-42");
    expect(userMessage(ApiError.network())).toBe("Что-то пошло не так. Код: —");
  });
});

describe("fieldErrors", () => {
  const e = new ApiError(422, {
    code: "validation_error",
    message: "Проверьте",
    request_id: "r",
    details: [
      { loc: ["body", "name"], msg: "Обязательное поле", type: "missing" },
      { loc: ["body", "data", "token"], msg: "Неверный токен", type: "invalid" },
      { loc: ["query", "limit"], msg: "Слишком много", type: "max" },
    ],
  });

  it("раскладывает details по полям относительно префикса", () => {
    expect(fieldErrors(e, ["body"])).toEqual({ name: "Обязательное поле", "data.token": "Неверный токен" });
    expect(fieldErrors(e, ["body", "data"])).toEqual({ token: "Неверный токен" });
  });

  it("находит ошибки без своего поля в форме", () => {
    expect(unmatchedErrors(e, ["body"], ["name"])).toEqual(["Неверный токен"]);
  });

  it("не падает на не-API ошибках", () => {
    expect(fieldErrors(new Error("x"))).toEqual({});
  });
});

describe("graphErrors", () => {
  it("делит ошибки на узлы, связи и общие", () => {
    const g = graphErrors([
      { loc: ["nodes", "n3", "settings", "sheet"], msg: "Обязательное поле", type: "missing" },
      { loc: ["edges", "e2"], msg: "Нет такого выхода", type: "edge" },
      { loc: ["graph"], msg: "Нужен один триггер", type: "graph.trigger_count" },
    ]);
    expect(Object.keys(g.nodes)).toEqual(["n3"]);
    expect(g.edges).toEqual({ e2: ["Нет такого выхода"] });
    expect(g.graph).toEqual(["Нужен один триггер"]);
  });
});
