import type { RJSFValidationError } from "@rjsf/utils";

/** Окончание по числу: 1 символ, 2 символа, 5 символов. */
function plural(n: number, one: string, few: string, many: string) {
  const m10 = n % 10;
  const m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
  return many;
}

const TYPES: Record<string, string> = {
  integer: "Нужно целое число",
  number: "Нужно число",
  string: "Нужен текст",
  boolean: "Нужно «да» или «нет»",
  array: "Нужен список",
  object: "Неверное значение",
};

const FORMATS: Record<string, string> = {
  uuid: "Выберите значение из списка",
  "date-time": "Неверная дата и время",
  date: "Неверная дата",
  time: "Неверное время",
  email: "Неверный адрес почты",
  uri: "Неверная ссылка",
};

/** Текст ошибки ajv по-русски; неизвестную ошибку оставляем как есть. */
export function errorText(e: Pick<RJSFValidationError, "name" | "params" | "message">): string {
  const p = (e.params ?? {}) as Record<string, unknown>;
  const limit = typeof p.limit === "number" ? p.limit : 0;
  switch (e.name) {
    case "required":
      return "Заполните это поле";
    case "minLength":
      return limit <= 1
        ? "Заполните это поле"
        : `Не короче ${limit} ${plural(limit, "символа", "символов", "символов")}`;
    case "maxLength":
      return `Не длиннее ${limit} ${plural(limit, "символа", "символов", "символов")}`;
    case "minimum":
      return `Не меньше ${limit}`;
    case "maximum":
      return `Не больше ${limit}`;
    case "exclusiveMinimum":
      return `Больше ${limit}`;
    case "exclusiveMaximum":
      return `Меньше ${limit}`;
    case "minItems":
      return `Добавьте хотя бы ${limit} ${plural(limit, "значение", "значения", "значений")}`;
    case "maxItems":
      return `Не больше ${limit} ${plural(limit, "значения", "значений", "значений")}`;
    case "uniqueItems":
      return "Значения не должны повторяться";
    case "type": {
      const t = Array.isArray(p.type) ? String(p.type[0]) : String(p.type);
      return TYPES[t] ?? "Неверный тип значения";
    }
    case "format":
      return FORMATS[String(p.format)] ?? "Неверный формат";
    case "pattern":
      return "Неверный формат";
    case "enum":
      return "Выберите один из вариантов";
    case "const":
      return "Недопустимое значение";
    case "multipleOf":
      return `Должно делиться на ${String(p.multipleOf)}`;
    case "additionalProperties":
      return "Лишнее поле";
    case "anyOf":
    case "oneOf":
      return "Неверное значение";
    default:
      return e.message ?? "Неверное значение";
  }
}

/** Для transformErrors формы: все сообщения — по-русски. */
export function localizeErrors(errors: RJSFValidationError[]): RJSFValidationError[] {
  return errors.map((e) => {
    const message = errorText(e);
    return { ...e, message, stack: e.property ? `${e.property} ${message}` : message };
  });
}
