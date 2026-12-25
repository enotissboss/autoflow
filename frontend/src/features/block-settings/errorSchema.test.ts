import { describe, expect, it } from "vitest";
import { nodeErrorsToSchema } from "./errorSchema";

describe("nodeErrorsToSchema", () => {
  it("кладёт ошибку к полю настроек, остальное — в общие", () => {
    const { schema, general } = nodeErrorsToSchema([
      { loc: ["nodes", "n3", "settings", "sheet"], msg: "Обязательное поле", type: "missing" },
      { loc: ["nodes", "n3", "settings", "values", 0], msg: "Пусто", type: "x" },
      { loc: ["nodes", "n3"], msg: "Блок не соединён", type: "x" },
    ]);
    expect(schema).toEqual({
      sheet: { __errors: ["Обязательное поле"] },
      values: { 0: { __errors: ["Пусто"] } },
    });
    expect(general).toEqual(["Блок не соединён"]);
  });
});
