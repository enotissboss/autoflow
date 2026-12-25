import { createContext, useContext } from "react";
import type { StepStatus } from "../../api/types";
import { type BlockCatalog } from "./blockCatalog";
import type { FlowItem } from "./edgeLabels";

export type RunStatus = StepStatus | "not_reached";

/** Пометка блока: есть проблема (warn) или отличие от другой версии схемы (changed / added / removed). */
export type NodeMark = "warn" | "changed" | "added" | "removed";

export type EditorContextValue = {
  blocks: BlockCatalog;
  /** Узлы с ошибками проверки (по loc ["nodes", id, ...]). */
  nodeErrors: Set<string>;
  /** Подсветка результата запуска; null — подсветки нет. */
  runStatus: Map<string, RunStatus> | null;
  nodeMarks?: Map<string, NodeMark>;
  /** Нажата подсказка «Не выбран бот» на блоке; нет — подсказка не показывается (просмотр запуска). */
  onMissingCredential?: (nodeId: string, field: string, credentialType: string) => void;
  /** Что блок берёт из прошлых блоков: строка «берёт: 📷 Фото» на карточке. */
  nodeTakes?: Map<string, FlowItem[]>;
  /** Сводка настроек под именем блока («В тот же чат: Привет…»). */
  nodeSummaries?: Map<string, string>;
  /** Кнопка «Разделить» / «Заменить» на старом блоке (этап Б); нет — кнопки не показываются. */
  onSplit?: (nodeId: string) => void;
  /** Совместная правка: блок выделил или правит другой участник — рамка его цвета, «Анна правит». */
  remoteMarks?: Map<string, { color: string; names: string[]; editing: string | null }>;
};

export const EditorContext = createContext<EditorContextValue>({
  blocks: new Map(),
  nodeErrors: new Set(),
  runStatus: null,
});

export const useEditorContext = () => useContext(EditorContext);
