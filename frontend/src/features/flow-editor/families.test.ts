import { describe, expect, it } from "vitest";
import catalog from "../../../docs/blocks.json";
import type { BlockDefinition } from "../../api/types";
import { FAMILIES, addConditionSettings, carrySettings, familyOf, rewireEdges } from "./families";

const known = new Set(catalog.sections.flatMap((s) => s.blocks.map((b) => b.type)));

const def = (type: string, props: Record<string, unknown>, ports = [{ id: "default", title: "Далее" }]) =>
  ({
    type,
    version: 1,
    category: "action",
    title: type,
    description: "",
    ports,
    settings_schema: { type: "object", properties: props },
    output_schema: {},
  }) as BlockDefinition;

describe("семейства блоков", () => {
  it("каждое действие — блок из каталога, и блок только в одном семействе", () => {
    const seen = new Set<string>();
    for (const f of FAMILIES)
      for (const a of f.actions)
        for (const t of [a.type, a.each].filter((x): x is string => !!x)) {
          expect(known, `${f.title}: ${t}`).toContain(t);
          expect(seen, t).not.toContain(t);
          seen.add(t);
        }
  });

  it("вариант «по списку» знает своё действие", () => {
    expect(familyOf("telegram.send_each")).toMatchObject({
      each: true,
      action: { type: "telegram.send_message" },
    });
    expect(familyOf("telegram.send_photo")?.family.title).toBe("Telegram");
    expect(familyOf("flow.stop")).toBeUndefined();
  });

  it("смена действия переносит поля с тем же именем и типом, остальное — по умолчанию", () => {
    const from = def("telegram.send_message", {
      credential_id: { type: "string" },
      chat_id: { type: "string" },
      text: { type: "string" },
      buttons: { type: "array" },
    });
    const to = def("telegram.send_photo", {
      credential_id: { type: "string" },
      chat_id: { type: "string" },
      caption: { type: "string", default: "" },
      buttons: { type: "string" },
    });
    const next = carrySettings(
      from,
      { credential_id: "c1", chat_id: "-1", text: "Привет", buttons: ["Да"] },
      to,
    );
    expect(next).toEqual({ credential_id: "c1", chat_id: "-1", caption: "" });
  });

  it("связи: тот же выход остаётся, единственный выход переходит, лишние убираются", () => {
    const edges = [
      { id: "e1", source: "n2", sourceHandle: "found" },
      { id: "e2", source: "n2", sourceHandle: "not_found" },
      { id: "e3", source: "n1", sourceHandle: "default" },
    ];
    const found = [{ id: "found" }, { id: "not_found" }];
    expect(rewireEdges("n2", edges, found, [{ id: "found" }, { id: "error" }]).map((e) => e.id)).toEqual([
      "e1",
      "e3",
    ]);
    expect(rewireEdges("n2", edges, found, [{ id: "default" }]).map((e) => e.id)).toEqual(["e3"]);
    expect(rewireEdges("n1", edges, [{ id: "default" }], [{ id: "done" }])).toContainEqual({
      id: "e3",
      source: "n1",
      sourceHandle: "done",
    });
  });

  it("«+ Добавить ещё условие»: проверка условия первой, вторая пустая", () => {
    expect(
      addConditionSettings("condition.text", { value: "{{ n1.text }}", operator: "equals", expected: "Да" }),
    ).toEqual({
      mode: "all",
      checks: [
        { value: "{{ n1.text }}", operator: "equals", expected: "Да" },
        { value: "", operator: "contains", expected: "" },
      ],
    });
    expect(
      addConditionSettings("condition.number", { value: "5", operator: "lt", number: "10" })?.checks,
    ).toContainEqual({ value: "5", operator: "num_lt", expected: "10" });
    // «между» и «≥» в «Нескольких условиях» нет — кнопки нет.
    expect(addConditionSettings("condition.number", { operator: "between" })).toBeNull();
    expect(addConditionSettings("condition.time", {})).toBeNull();
  });
});
