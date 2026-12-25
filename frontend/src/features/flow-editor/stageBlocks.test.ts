import type { Edge } from "@xyflow/react";
import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { buildCatalog, portsOf } from "./blockCatalog";
import { summaryOf } from "./blockMeta";
import type { BlockFlowNode } from "./graphConvert";
import { describeTemplateFor, templateOptions } from "./templates";

const chip = () => "Сумма";

describe("сводки блоков данных и таблиц", () => {
  it("формула, ячейки, действия", () => {
    expect(summaryOf("data.math", { a: "{{ n1.x }}", operation: "mul", b: "1,2", digits: 2 }, chip)).toBe(
      "Сумма × 1,2, до 2 знаков",
    );
    expect(summaryOf("data.math", { a: "200", operation: "percent", b: "15" }, chip)).toBe("15% от 200");
    expect(summaryOf("google_sheets.find_row", { column: "Телефон", value: "{{ n1.x }}" }, chip)).toBe(
      "Телефон = Сумма",
    );
    expect(
      summaryOf("google_sheets.update_row", { row_number: "5", cells: ["Статус = да", "Ответ = нет"] }, chip),
    ).toBe("строка 5, Статус, Ответ");
    expect(summaryOf("data.datetime", { action: "shift", amount: "2", unit: "days" }, chip)).toBe(
      "Сейчас + 2 дн.",
    );
    expect(summaryOf("data.split_text", { separator: "," }, chip)).toBe("Разделить по «,»");
    expect(summaryOf("flow.stop", { status: "error", message: "нет данных" }, chip)).toBe(
      "С ошибкой, нет данных",
    );
    expect(summaryOf("condition.all_any", { mode: "any", checks: [{}, {}, {}] }, chip)).toBe("Любое из 3");
  });
});

describe("поля «ИИ достанет поля» — названиями из настроек", () => {
  const ai = {
    type: "ai.extract",
    version: 1,
    category: "transform",
    title: "ИИ: достать данные",
    ports: [],
    settings_schema: {},
    output_schema: {
      properties: {
        field_1: { title: "Поле 1" },
        field_2: { title: "Поле 2" },
        field_3: { title: "Поле 3" },
        found: { title: "Хоть одно поле найдено" },
      },
    },
  } as unknown as BlockDefinition;
  const send = { ...ai, type: "telegram.send_message", output_schema: {} } as unknown as BlockDefinition;
  const blocks = buildCatalog([ai, send]);
  const nodes: BlockFlowNode[] = [
    {
      id: "n1",
      type: "block",
      position: { x: 0, y: 0 },
      data: { blockType: "ai.extract", version: 1, settings: { fields: ["Имя", "Телефон"] } },
    },
    {
      id: "n2",
      type: "block",
      position: { x: 0, y: 0 },
      data: { blockType: "telegram.send_message", version: 1, settings: {} },
    },
  ];
  const edges: Edge[] = [{ id: "e1", source: "n1", target: "n2" }];

  it("в списке данных: «Имя», «Телефон», без лишнего третьего поля", () => {
    const labels = templateOptions("n2", nodes, edges, blocks).map((o) => o.label);
    expect(labels).toEqual(["Имя", "Телефон", "Хоть одно поле найдено"]);
  });

  it("чип в поле — тоже названием", () => {
    expect(describeTemplateFor(nodes, blocks)("n1", "field_2", "{{ n1.field_2 }}").label).toBe("Телефон");
  });
});

describe("сводки этапа Г", () => {
  it("время и реакции", () => {
    expect(summaryOf("schedule.interval", { every: 15, unit: "minutes" }, chip)).toBe("Каждые 15 мин");
    expect(
      summaryOf(
        "schedule.interval",
        {
          every: 1,
          unit: "hours",
          work_hours_only: true,
          weekdays: [1, 2, 3, 4, 5],
          start: "09:00",
          end: "18:00",
        },
        chip,
      ),
    ).toBe("Каждые 1 ч, Пн–Пт 09:00–18:00");
    expect(summaryOf("flow.pause", { mode: "until", until: "09:00" }, chip)).toBe("До 09:00");
    expect(summaryOf("telegram.reaction_received", { emojis: [] }, chip)).toBe("Любая реакция");
    expect(summaryOf("telegram.set_reaction", { emoji: "👀" }, chip)).toBe("👀");
  });
});

describe("выходы из настроек (этап Д)", () => {
  const sw = {
    type: "condition.switch",
    version: 1,
    category: "condition",
    title: "Развилка",
    ports: [{ id: "other", title: "Другое" }],
    port_options: { setting: "cases", prefix: "case_", extra: [{ id: "other", title: "Другое" }], limit: 3 },
    settings_schema: {},
    output_schema: {},
  } as unknown as BlockDefinition;

  it("по выходу на вариант, затем «Другое»; лишние варианты не становятся выходами", () => {
    expect(portsOf(sw, { cases: ["Жалоба", "", "Заказ", "Ещё"] })).toEqual([
      { id: "case_1", title: "Жалоба" },
      { id: "case_2", title: "Вариант 2" },
      { id: "case_3", title: "Заказ" },
      { id: "other", title: "Другое" },
    ]);
    expect(portsOf(sw, {})).toEqual([{ id: "other", title: "Другое" }]);
  });

  it("сводки", () => {
    expect(summaryOf("condition.switch", { value: "{{ n1.x }}", cases: ["a", "b"] }, chip)).toBe(
      "Сумма: 2 варианта",
    );
    expect(summaryOf("telegram.ask_buttons", { text: "Берём?", buttons: ["Да", "Нет"] }, chip)).toBe(
      "Берём?, [Да] [Нет]",
    );
    expect(summaryOf("data.remember", { key: "счётчик", action: "add" }, chip)).toBe("счётчик + 1");
  });
});
