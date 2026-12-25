import { Controls, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import { useMemo } from "react";
import type { BlockDefinition, Graph } from "../../api/types";
import { nodeTypes } from "../flow-editor/nodeTypes";
import { EditorContext, type RunStatus } from "../flow-editor/EditorContext";
import { graphToFlow } from "../flow-editor/graphConvert";
import { CanvasBackground } from "../flow-editor/CanvasBackground";
import { useComputedColorScheme } from "@mantine/core";
import { buildCatalog } from "../flow-editor/blockCatalog";

/** Схема версии только для чтения, с подсветкой результата запуска. */
export function ExecutionGraph({
  graph,
  blocks,
  runStatus,
}: {
  graph: Graph;
  blocks: BlockDefinition[];
  runStatus: Map<string, RunStatus>;
}) {
  const colorScheme = useComputedColorScheme("dark");
  const { nodes, edges } = useMemo(() => graphToFlow(graph), [graph]);
  const ctx = useMemo(
    () => ({ blocks: buildCatalog(blocks), nodeErrors: new Set<string>(), runStatus }),
    [blocks, runStatus],
  );
  const styledEdges = edges.map((e) => {
    const passed = runStatus.has(e.source) && runStatus.has(e.target);
    return { ...e, animated: false, className: passed ? "aa-edge--passed" : "aa-edge--idle" };
  });
  return (
    <EditorContext.Provider value={ctx}>
      <ReactFlowProvider>
        <ReactFlow
          colorMode={colorScheme}
          proOptions={{ hideAttribution: true }}
          nodes={nodes}
          edges={styledEdges}
          nodeTypes={nodeTypes}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          fitView
        >
          <CanvasBackground />
          <Controls showInteractive={false} />
        </ReactFlow>
      </ReactFlowProvider>
    </EditorContext.Provider>
  );
}
