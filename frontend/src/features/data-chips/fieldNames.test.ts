import { describe, expect, it } from "vitest";
import { blockIcon, fieldName, knownFieldName } from "./fieldNames";

const message = [
  "message.message_id",
  "message.text",
  "message.date",
  "message.chat.id",
  "message.chat.type",
  "message.chat.title",
  "message.from.id",
  "message.from.username",
  "message.from.first_name",
];
const user = (p: string) => [`${p}.id`, `${p}.username`, `${p}.first_name`];
const photo = ["photo.file_id", "photo.file_unique_id", "photo.width", "photo.height"];

/** Пути output_schema всех блоков каталога (backend/allautimize/application/blocks). */
const CATALOG: Record<string, string[]> = {
  "telegram.message_received": [...message, "text", "has_photo", ...photo],
  "telegram.wait_message": [
    "received",
    "text",
    "message_id",
    "chat_id",
    ...user("from"),
    "date",
    "has_photo",
    ...photo,
  ],
  "telegram.wait_reaction": ["received", "emoji", ...user("user"), "message_id", "chat_id"],
  "telegram.send_message": ["message_id"],
  "telegram.send_photo": ["message_id"],
  "ai.ask": ["text", "model", "tokens", "cost"],
  "condition.text_contains": ["matched"],
  "google_sheets.append_row": ["updated_range"],
  "google_sheets.read_range": ["values", "rows", "text", "row_count"],
  "schedule.daily": ["scheduled_at", "date", "time", "weekday"],
};

describe("словарь названий данных", () => {
  it.each(Object.entries(CATALOG))("у каждого поля %s есть русское название", (type, paths) => {
    for (const path of paths) {
      const name = knownFieldName(type, path);
      expect(name, `${type}: ${path}`).toBeDefined();
      expect(name!.label).toMatch(/[а-яё]/i);
      expect(name!.icon).not.toBe("");
    }
  });

  it("называет поля понятно", () => {
    expect(fieldName("telegram.message_received", "photo.file_id")).toEqual({ icon: "📷", label: "Фото" });
    expect(fieldName("telegram.message_received", "message.from.first_name").label).toBe("Имя отправителя");
    expect(fieldName("telegram.message_received", "message.text").label).toBe("Текст сообщения");
    expect(fieldName("ai.ask", "text")).toEqual({ icon: "✨", label: "Ответ ИИ" });
  });

  it("одно имя поля в разных блоках — разные названия", () => {
    expect(fieldName("ai.ask", "text").label).not.toBe(fieldName("google_sheets.read_range", "text").label);
    expect(fieldName("telegram.send_message", "message_id").label).toBe("ID отправленного сообщения");
  });

  it("путь внутрь списка — по известному началу", () => {
    expect(fieldName("google_sheets.read_range", "values.0.1").label).toBe("Строки таблицы › 0.1");
  });

  it("незнакомое поле — title из схемы, иначе сырой путь", () => {
    const schema = { properties: { extra: { title: "Доп. поле" } } };
    expect(fieldName("new.block", "extra", schema).label).toBe("Доп. поле");
    expect(fieldName("new.block", "a.b").label).toBe("a.b");
  });

  it("иконка блока по типу или по сервису", () => {
    expect(blockIcon("ai.ask")).toBe("✨");
    expect(blockIcon("telegram.new_block")).toBe("✈️");
    expect(blockIcon("unknown")).toBe("🧩");
  });
});
