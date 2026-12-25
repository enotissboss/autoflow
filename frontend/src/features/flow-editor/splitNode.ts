import type { Edge } from "@xyflow/react";
import { blockOf, type BlockCatalog } from "./blockCatalog";
import { DEFAULT_PORT, type BlockFlowNode } from "./graphConvert";

/**
 * Переход старых блоков на новые (ТЗ «блоки редактора», этап Б), по кнопке на блоке:
 * — триггер «Сообщение в Telegram» v2 с фильтрами → v3 и под ним «Что в сообщении» / «Сравнить текст»;
 * — «Текст содержит» → «Сравнить текст» с теми же настройками и связями.
 * Меняется только черновик: в работу попадает после публикации, отменяется Ctrl+Z.
 */

export type SplitKind = "trigger" | "replace_text";

const TRIGGER = "telegram.message_received";
/** Высота шага, на который сдвигаются блоки ниже триггера, чтобы условия встали между. */
const ROW = 150;

const has = (blocks: BlockCatalog, type: string, version = 1) => !!blockOf(blocks, type, version);

/** Что можно сделать с блоком: разделить триггер, заменить условие; null — ничего. */
export function splitKind(node: BlockFlowNode, blocks: BlockCatalog): SplitKind | null {
  const { blockType, version, settings } = node.data;
  if (blockType === TRIGGER && version === 2) {
    const filtered = (settings.content ?? "any") !== "any" || (settings.condition ?? "none") !== "none";
    const ready =
      has(blocks, TRIGGER, 3) && has(blocks, "condition.text") && has(blocks, "condition.message_content");
    return filtered && ready ? "trigger" : null;
  }
  if (blockType === "condition.text_contains" && has(blocks, "condition.text")) return "replace_text";
  return null;
}

type Ids = { node: () => string; edge: () => string };

export function applySplit(
  nodeId: string,
  nodes: BlockFlowNode[],
  edges: Edge[],
  blocks: BlockCatalog,
  ids: Ids,
): { nodes: BlockFlowNode[]; edges: Edge[] } | null {
  const node = nodes.find((n) => n.id === nodeId);
  const kind = node && splitKind(node, blocks);
  if (!node || !kind) return null;
  const s = node.data.settings;

  if (kind === "replace_text") {
    const settings = {
      value: s.value ?? "",
      operator: "contains",
      expected: s.contains ?? "",
      case_sensitive: !!s.case_sensitive,
    };
    return {
      nodes: nodes.map((n) =>
        n.id === nodeId
          ? { ...n, data: { ...n.data, blockType: "condition.text", version: 1, settings } }
          : n,
      ),
      edges,
    };
  }

  // Триггер v2 → v3 + цепочка условий; прежние связи триггера идут от «Да» последнего условия.
  const ref = (path: string) => `{{ ${nodeId}.${path} }}`;
  const chain: Pick<BlockFlowNode["data"], "blockType" | "version" | "settings">[] = [];
  if ((s.content ?? "any") !== "any")
    chain.push({
      blockType: "condition.message_content",
      version: 1,
      settings: {
        expected: s.content === "text" ? "text" : "photo",
        text: ref("text"),
        photo: ref("photo.file_id"),
      },
    });
  if ((s.condition ?? "none") !== "none")
    chain.push({
      blockType: "condition.text",
      version: 1,
      settings: {
        value: ref("text"),
        operator: s.condition,
        expected: s.text ?? "",
        case_sensitive: !!s.case_sensitive,
      },
    });

  const { x, y } = node.position;
  const shift = chain.length * ROW;
  const added: BlockFlowNode[] = chain.map((c, i) => ({
    id: ids.node(),
    type: "block",
    position: { x, y: y + (i + 1) * ROW },
    data: c,
  }));
  const trigger: BlockFlowNode = {
    ...node,
    data: {
      ...node.data,
      version: 3,
      settings: {
        credential_id: s.credential_id,
        chat_ids: s.chat_ids ?? [],
        exclude_chat_ids: s.exclude_chat_ids ?? [],
      },
    },
  };
  const last = added[added.length - 1];
  const chainEdges: Edge[] = added.map((n, i) => ({
    id: ids.edge(),
    source: i === 0 ? nodeId : added[i - 1].id,
    target: n.id,
    sourceHandle: i === 0 ? DEFAULT_PORT : "true",
  }));
  return {
    nodes: [
      // Блоки ниже триггера сдвигаются вниз, чтобы условия встали между.
      ...nodes.map((n) =>
        n.id === nodeId
          ? trigger
          : n.position.y > y
            ? { ...n, position: { x: n.position.x, y: n.position.y + shift } }
            : n,
      ),
      ...added,
    ],
    edges: [
      ...edges.map((e) => (e.source === nodeId ? { ...e, source: last.id, sourceHandle: "true" } : e)),
      ...chainEdges,
    ],
  };
}
