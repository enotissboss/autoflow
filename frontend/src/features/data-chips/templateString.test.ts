import { describe, expect, it } from "vitest";
import type { DescribeTemplate } from "../flow-editor/templates";
import { buildFragment } from "./chipDom";
import { NBSP, parseTemplate, serializeDom, serializeSegments } from "./templateString";

const describeStub: DescribeTemplate = (nodeId, path, raw) =>
  nodeId && path ? { icon: "💬", label: path, source: nodeId } : { icon: "⚠️", label: raw, source: null };

const roundTrip = (value: string) => {
  const div = document.createElement("div");
  div.appendChild(buildFragment(value, describeStub));
  return serializeDom(div);
};

describe("строка ↔ чипы", () => {
  it("делит строку на текст и шаблоны", () => {
    expect(parseTemplate("Привет, {{ n1.message.from.first_name }}!")).toEqual([
      { kind: "text", text: "Привет, " },
      {
        kind: "chip",
        raw: "{{ n1.message.from.first_name }}",
        nodeId: "n1",
        path: "message.from.first_name",
      },
      { kind: "text", text: "!" },
    ]);
  });

  it("сохраняет шаблон как есть, даже без пробелов", () => {
    expect(parseTemplate("{{n2.text}}")).toEqual([
      { kind: "chip", raw: "{{n2.text}}", nodeId: "n2", path: "text" },
    ]);
  });

  it("непонятный шаблон — чип без пути", () => {
    const [seg] = parseTemplate("{{ n5.message.photo[-1].file_id }}");
    expect(seg).toMatchObject({ kind: "chip", nodeId: null, path: null });
    expect(parseTemplate("{{ n5 }}")[0]).toMatchObject({ kind: "chip", nodeId: "n5", path: null });
  });

  it("одиночные скобки — обычный текст", () => {
    expect(parseTemplate("{ не шаблон } {{")).toEqual([{ kind: "text", text: "{ не шаблон } {{" }]);
  });

  it.each([
    "",
    "просто текст",
    "{{ n1.message.text }}",
    "Фото от {{ n1.message.from.first_name }} ({{ n1.message.chat.id }})",
    "{{ n1.text }}{{ n2.text }}",
    "строка 1\nстрока 2 {{ n3.text }}\n",
    "{{ n5.message.photo[-1].file_id }} и {{n1.text}}",
  ])("строка → чипы → строка без изменений: %j", (value) => {
    expect(serializeSegments(parseTemplate(value))).toBe(value);
    expect(roundTrip(value)).toBe(value);
  });

  it("чип в поле показывает подпись, а сериализуется шаблоном", () => {
    const div = document.createElement("div");
    div.appendChild(buildFragment("a {{ n1.text }} b", describeStub));
    const chip = div.querySelector("[data-template]")!;
    expect(chip.getAttribute("contenteditable")).toBe("false");
    expect(chip.textContent).toContain("text");
    expect(serializeDom(div)).toBe("a {{ n1.text }} b");
  });

  it("неразрывные пробелы и служебный <br> браузера не попадают в строку", () => {
    const div = document.createElement("div");
    div.innerHTML = `a${NBSP}b <span data-template="{{ n1.text }}">x</span><br>`;
    expect(serializeDom(div)).toBe("a b {{ n1.text }}");
  });

  it("строки-блоки (<div>) — переносы", () => {
    const div = document.createElement("div");
    div.innerHTML = "раз<div>два</div><div>три</div>";
    expect(serializeDom(div)).toBe("раз\nдва\nтри");
  });
});
