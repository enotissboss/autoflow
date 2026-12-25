import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { daysText, matchesQuery, metaOf, plain, summaryOf } from "./blockMeta";

const def = (type: string, category: BlockDefinition["category"], title = type): BlockDefinition =>
  ({
    type,
    version: 1,
    category,
    title,
    description: "",
    ports: [],
    settings_schema: {},
    output_schema: {},
  }) as unknown as BlockDefinition;

const chip = (nodeId: string, path: string) =>
  path === "message.chat.id" ? "тот же чат" : nodeId && "Имя";

describe("вид блоков", () => {
  it("известный блок — группа, короткое имя и форма из словаря", () => {
    expect(metaOf(def("telegram.wait_message", "action"))).toMatchObject({
      group: "wait",
      short: "Ждать ответ",
      shape: "wait",
    });
    expect(metaOf(def("condition.text_contains", "condition")).shape).toBe("condition");
  });

  it("неизвестный блок — группа по типу, форма по категории", () => {
    expect(metaOf(def("google_sheets.something", "action", "Что-то"))).toMatchObject({
      group: "sheets",
      short: "Что-то",
      shape: "action",
    });
    expect(metaOf(def("x.y", "trigger")).group).toBe("start");
  });

  it("поиск по синонимам и короткому имени", () => {
    expect(matchesQuery(def("condition.text_contains", "condition", "Текст содержит"), "если")).toBe(true);
    expect(matchesQuery(def("ai.ask", "transform", "Запрос к ИИ"), "спросить")).toBe(true);
    expect(matchesQuery(def("ai.ask", "transform", "Запрос к ИИ"), "таблица")).toBe(false);
  });

  it("сводка: чипы словами, длинное — с многоточием", () => {
    expect(
      summaryOf(
        "telegram.send_message",
        { chat_id: "{{ n1.message.chat.id }}", text: "Привет, {{ n1.message.from.first_name }}!" },
        chip,
      ),
    ).toBe("в тот же чат, Привет, Имя!");
    expect(plain("x".repeat(80), chip)).toHaveLength(48);
    expect(summaryOf("unknown.block", {}, chip)).toBe("");
  });

  it("дни недели коротко", () => {
    expect(daysText([1, 2, 3, 4, 5])).toBe("Пн–Пт");
    expect(daysText([6, 7])).toBe("Сб, Вс");
    expect(daysText([])).toBe("каждый день");
  });
});
