import { NodeResizer, useReactFlow, type NodeProps } from "@xyflow/react";
import { memo } from "react";
import type { BlockFlowNode } from "./graphConvert";

/** Максимум текста заметки (как в контракте Graph.notes). */
const MAX_NOTE_TEXT = 2000;

/** Заметка на холсте: текст для себя, без входов и выходов; меняет размер, не выполняется. */
function NoteNodeImpl({ id, data, selected }: NodeProps<BlockFlowNode>) {
  const { updateNodeData } = useReactFlow<BlockFlowNode>();
  const text = typeof data.settings.text === "string" ? data.settings.text : "";
  return (
    <div className="aa-note" data-selected={selected || undefined} data-testid={`note-${id}`}>
      <NodeResizer isVisible={!!selected} minWidth={140} minHeight={80} />
      <textarea
        // nodrag: в тексте выделяют и печатают, а не тащат заметку; тащат за край.
        className="nodrag nowheel"
        aria-label="Текст заметки"
        placeholder="Заметка…"
        maxLength={MAX_NOTE_TEXT}
        value={text}
        onChange={(e) => updateNodeData(id, { settings: { text: e.currentTarget.value } })}
      />
    </div>
  );
}

export const NoteNode = memo(NoteNodeImpl);
