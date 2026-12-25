import { describe, expect, it } from "vitest";
import { errorText, localizeErrors } from "./errorText";

const e = (name: string, params: object = {}) => ({ name, params, message: "must …" });

describe("ошибки формы по-русски", () => {
  it.each([
    [e("required", { missingProperty: "credential_id" }), "Заполните это поле"],
    [e("minLength", { limit: 1 }), "Заполните это поле"],
    [e("minLength", { limit: 3 }), "Не короче 3 символов"],
    [e("maxLength", { limit: 1 }), "Не длиннее 1 символа"],
    [e("maxLength", { limit: 4096 }), "Не длиннее 4096 символов"],
    [e("minimum", { limit: 1 }), "Не меньше 1"],
    [e("maximum", { limit: 10080 }), "Не больше 10080"],
    [e("type", { type: "integer" }), "Нужно целое число"],
    [e("format", { format: "uuid" }), "Выберите значение из списка"],
    [e("pattern", { pattern: "^\\d\\d:\\d\\d$" }), "Неверный формат"],
    [e("enum", { allowedValues: ["a"] }), "Выберите один из вариантов"],
    [e("minItems", { limit: 1 }), "Добавьте хотя бы 1 значение"],
  ])("%o → %s", (err, text) => {
    expect(errorText(err)).toBe(text);
  });

  it("нет английских «must …» после перевода", () => {
    const out = localizeErrors([
      {
        name: "required",
        property: ".bot",
        message: "must have required property 'Бот'",
        params: {},
        stack: "",
      },
    ]);
    expect(out[0].message).toBe("Заполните это поле");
    expect(out[0].stack).not.toMatch(/must/);
  });
});
