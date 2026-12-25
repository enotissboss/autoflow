import type { BlockDefinition, Graph } from "../../api/types";
import { buildCatalog } from "./blockCatalog";
import { validateGraph } from "./validateGraph";

const block = (type: string, category: string, schema: object = {}, credential_type: string | null = null) =>
  ({
    type,
    version: 1,
    category,
    title: type,
    credential_type,
    ports: [{ id: "default", title: "Далее" }],
    settings_schema: { type: "object", ...schema },
  }) as unknown as BlockDefinition;

const blocks = buildCatalog([
  block(
    "trigger",
    "trigger",
    { required: ["credential_id"], properties: { credential_id: { type: "string", title: "Бот" } } },
    "telegram_bot",
  ),
  block("send", "action", {
    required: ["text"],
    properties: { text: { type: "string", title: "Текст", minLength: 1 } },
  }),
]);

const node = (id: string, type: string, settings: Record<string, unknown> = {}) => ({
  id,
  type,
  version: 1,
  settings,
  ui: { x: 0, y: 0 },
});
const edge = (id: string, source: string, target: string) => ({ id, source, source_port: "default", target });
const label = (id: string) => `#${id}`;
const graph = (nodes: Graph["nodes"], edges: Graph["edges"] = []): Graph => ({
  schema_version: 1,
  nodes,
  edges,
});
const messages = (g: Graph) => validateGraph(g, blocks, label).map((p) => p.message);

describe("validateGraph", () => {
  it("правильная схема — без проблем", () => {
    const g = graph(
      [node("n1", "trigger", { credential_id: "x" }), node("n2", "send", { text: "{{ n1.message.text }}" })],
      [edge("e1", "n1", "n2")],
    );
    expect(messages(g)).toEqual([]);
  });

  it("несколько триггеров: можно, данные одного после слияния — проблема", () => {
    const two = (text: string) =>
      graph(
        [
          node("n1", "trigger", { credential_id: "x" }),
          node("n2", "trigger", { credential_id: "y" }),
          node("n3", "send", { text }),
        ],
        [edge("e1", "n1", "n3"), edge("e2", "n2", "n3")],
      );
    expect(messages(two("Привет"))).toEqual([]);
    expect(messages(two("{{ n1.message.text }}"))).toEqual(["«#n3»: данных «#n1» нет при запуске от «#n2»"]);
    const many = graph(
      Array.from({ length: 11 }, (_, i) => node(`t${i}`, "trigger", { credential_id: "x" })),
    );
    expect(messages(many)).toContain("Триггеров не больше 10");
  });

  it("пустая схема и схема без триггера", () => {
    expect(messages(graph([]))).toEqual(["Схема пустая: добавьте триггер из палитры"]);
    expect(messages(graph([node("n1", "send", { text: "a" })]))).toContain(
      "Нет триггера: схема должна начинаться с триггера",
    );
  });

  it("незаполненные поля и не выбранное подключение", () => {
    const g = graph([node("n1", "trigger"), node("n2", "send", { text: "" })], [edge("e1", "n1", "n2")]);
    expect(messages(g)).toEqual(["«#n1»: не выбрано подключение «Бот»", "«#n2»: не заполнено поле «Текст»"]);
  });

  it("несвязанный блок и блок без связи с триггером", () => {
    const g = graph(
      [
        node("n1", "trigger", { credential_id: "x" }),
        node("n2", "send", { text: "a" }),
        node("n3", "send", { text: "a" }),
        node("n4", "send", { text: "a" }),
      ],
      [edge("e1", "n3", "n4")],
    );
    expect(messages(g)).toEqual([
      "«#n2» ни с чем не связан",
      "«#n3» не связан с триггером",
      "«#n4» не связан с триггером",
    ]);
  });

  it("данные из блока, который выполняется позже, и цикл", () => {
    const g = graph(
      [
        node("n1", "trigger", { credential_id: "x" }),
        node("n2", "send", { text: "{{ n3.x }}" }),
        node("n3", "send", { text: "a" }),
      ],
      [edge("e1", "n1", "n2"), edge("e2", "n2", "n3")],
    );
    expect(messages(g)).toEqual(["«#n2» берёт данные из «#n3», который выполняется не раньше"]);

    const loop = graph(g.nodes, [...g.edges, edge("e3", "n3", "n2")]);
    expect(messages(loop)[0]).toMatch(/^Схема зациклена/);
  });
});
