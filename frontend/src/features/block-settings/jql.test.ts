import { describe, expect, it } from "vitest";
import cases from "../../../docs/jql-cases.json";
import { buildJql, quote } from "./jql";

describe("предпросмотр JQL конструктора Jira", () => {
  it.each(cases.cases.map((c) => [c.name, c] as const))("%s — как на бэкенде", (_, c) => {
    expect(buildJql(c.settings)).toBe(c.jql);
  });

  it("экранирует кавычки и обратный слэш", () => {
    expect(quote('a"b\\c')).toBe('"a\\"b\\\\c"');
  });

  it("неверная дата и id поля — понятная ошибка", () => {
    expect(() => buildJql({ project: "P", created: "range", created_from: "01.10.2026" })).toThrow(
      "ГГГГ-ММ-ДД",
    );
    expect(() => buildJql({ project: "P", conditions: [{ field: "a b) OR (x" }] })).toThrow("не id поля");
  });
});
