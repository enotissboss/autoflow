import { act, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { buildCatalog } from "../flow-editor/blockCatalog";
import { setEditorSettings } from "../flow-editor/editorSettings";
import { graphToFlow } from "../flow-editor/graphConvert";
import { SettingsPanel } from "./SettingsPanel";

const block = (type: string, title: string, settings: object, output: object): BlockDefinition => ({
  type,
  version: 1,
  category: "action",
  title,
  description: "",
  ports: [{ id: "default", title: "Далее" }],
  settings_schema: { type: "object", properties: settings },
  output_schema: { type: "object", properties: output },
});

describe("«Показать как код» — только глобальная настройка", () => {
  it("в панели блока переключателя нет; настройка переключает чипы и сырую строку", () => {
    const catalog = buildCatalog([
      block("src", "Источник", {}, { text: { type: "string" } }),
      block("dst", "Получатель", { text: { type: "string", title: "Текст" } }, {}),
    ]);
    const { nodes, edges } = graphToFlow({
      schema_version: 1,
      nodes: [
        { id: "n1", type: "src", version: 1, settings: {}, ui: { x: 0, y: 0 } },
        { id: "n2", type: "dst", version: 1, settings: { text: "Привет {{ n1.text }}" }, ui: { x: 0, y: 0 } },
      ],
      edges: [{ id: "e1", source: "n1", source_port: "default", target: "n2" }],
    });
    const selected = nodes.map((n) => (n.id === "n2" ? { ...n, selected: true } : n));
    const props = {
      nodes: selected,
      edges,
      blocks: catalog,
      nodeErrors: {},
      edgeErrors: {},
      onSettingsChange: () => {},
      onDeleteNode: () => {},
      onDeleteEdge: () => {},
      onDuplicateNode: () => {},
      onTitleChange: () => {},
    };
    act(() => setEditorSettings({ templatesAsCode: false }));
    renderWithProviders(<SettingsPanel {...props} />);
    expect(screen.queryByText("Показать как код")).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Текст" })).toHaveTextContent("Источник");

    act(() => setEditorSettings({ templatesAsCode: true }));
    expect(screen.getByDisplayValue("Привет {{ n1.text }}")).toBeInTheDocument();
    act(() => setEditorSettings({ templatesAsCode: false }));
  });
});
