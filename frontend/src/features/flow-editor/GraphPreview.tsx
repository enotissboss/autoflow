import { Box, useComputedColorScheme } from "@mantine/core";
import { Controls, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import { useMemo } from "react";
import type { BlockDefinition, Graph } from "../../api/types";
import { buildCatalog } from "./blockCatalog";
import { CanvasBackground } from "./CanvasBackground";
import { EditorContext, type NodeMark } from "./EditorContext";
import { graphToFlow } from "./graphConvert";
import { nodeTypes } from "./nodeTypes";

/** Схема только для просмотра, с пометками блоков (версии, предложение ИИ). */
export function GraphPreview({
  graph,
  blocks,
  marks,
  height = 420,
}: {
  graph: Graph;
  blocks: BlockDefinition[];
  marks?: Map<string, NodeMark>;
  height?: number | string;
}) {
  const colorScheme = useComputedColorScheme("dark");
  const flow = useMemo(() => graphToFlow(graph), [graph]);
  const ctx = useMemo(
    () => ({ blocks: buildCatalog(blocks), nodeErrors: new Set<string>(), runStatus: null, nodeMarks: marks }),
    [blocks, marks],
  );
  return (
    <Box h={height} style={{ border: "1px solid var(--mantine-color-default-border)", borderRadius: 8 }}>
      <EditorContext.Provider value={ctx}>
        <ReactFlowProvider>
          <ReactFlow
            colorMode={colorScheme}
            proOptions={{ hideAttribution: true }}
            nodes={flow.nodes}
            edges={flow.edges}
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
    </Box>
  );
}
