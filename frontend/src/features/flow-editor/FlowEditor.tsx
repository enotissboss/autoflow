import { blockOf, portsOf, buildCatalog } from "./blockCatalog";
import {
  addEdge,
  Controls,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Connection,
  type Edge,
} from "@xyflow/react";
import { getDefaultFormState, type RJSFSchema } from "@rjsf/utils";
import validator from "@rjsf/validator-ajv8";
import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  type ReactNode,
} from "react";
import type { BlockDefinition, Graph } from "../../api/types";
import { confirmAction } from "../../components/ConfirmDialog";
import { DELETE_BLOCK_SKIP_KEY } from "../../components/skipConfirm";
import { readStorage, writeStorage } from "../../lib/storage";
import { nodeTypes } from "./nodeTypes";
import { edgeTypes } from "./edgeTypes";
import type { DataEdgeType } from "./DataEdge";
import { edgeFlow, nodeTakes } from "./edgeLabels";
import { summaryOf } from "./blockMeta";
import { applySplit } from "./splitNode";
import { carrySettings, rewireEdges } from "./families";
import { describeTemplateFor } from "./templates";
import { EditorContext, type EditorContextValue, type NodeMark, type RunStatus } from "./EditorContext";
import { useEditorSettings } from "./editorSettings";
import { useMediaQuery } from "@mantine/hooks";
import {
  flowToGraph,
  freeOffset,
  graphToFlow,
  isNote,
  NOTE_BLOCK_TYPE,
  NOTE_SIZE,
  STACK_STEP,
  type BlockFlowNode,
} from "./graphConvert";
import { NOTE_TYPE } from "./blockMeta";
import { History } from "./history";
import { createIdGenerator } from "./ids";
import { DND_TYPE } from "./Palette";
import { copySelection, nodeLabel, pasteClip, type Clip } from "./selection";
import { CanvasBackground } from "./CanvasBackground";
import { autofillSettings, downstreamNodeIds } from "./templates";
import { MAX_TRIGGERS } from "./validateGraph";
import { layoutPositions } from "./autoLayout";
import { useComputedColorScheme } from "@mantine/core";

/** Пауза после последней правки, после которой она попадает в историю отмены (печать, перетаскивание). */
const HISTORY_SETTLE_MS = 400;
const PASTE_OFFSET = STACK_STEP;
/** На сколько мс подсвечивается блок, к которому перешли из списка проблем. */
const FLASH_MS = 1600;
const CLIPBOARD_KEY = "af.editor.clipboard";

export type PasteResult = { pasted: number; skippedTrigger: boolean };

export type FlowEditorHandle = {
  addBlock: (def: BlockDefinition) => void;
  /** Заметка на холсте в центре видимой области. */
  addNote: () => void;
  updateSettings: (nodeId: string, settings: Record<string, unknown>) => void;
  /**
   * Другое действие семейства («Что сделать»): тип узла, общие настройки и подходящие связи остаются.
   * `settings` — готовые настройки нового блока (условие → «Несколько условий»).
   */
  changeBlock: (nodeId: string, def: BlockDefinition, settings?: Record<string, unknown>) => void;
  /** Название блока от пользователя; пусто — название типа. */
  updateTitle: (nodeId: string, title: string) => void;
  deleteNode: (nodeId: string) => void;
  deleteEdge: (edgeId: string) => void;
  undo: () => void;
  redo: () => void;
  /** Скопировать выделенные блоки. false — ничего не выделено. */
  copy: () => boolean;
  paste: () => PasteResult;
  duplicate: () => PasteResult;
  /** Удалить выделенные блоки и связи (с подтверждением для блоков). */
  deleteSelected: () => void;
  selectNode: (nodeId: string) => void;
  /** Заменить всю схему (откат к версии); шаг попадает в историю отмены. */
  replaceGraph: (graph: Graph) => void;
  /** «Выровнять»: блоки слоями сверху вниз без пересечений; шаг попадает в историю отмены. */
  autoLayout: () => void;
  /** Совместная правка: схема с чужими правками — без записи в историю, выделение сохраняется. */
  applyRemote: (graph: Graph) => void;
};

export type HistoryState = { canUndo: boolean; canRedo: boolean };

type Props = {
  initialGraph: Graph;
  blocks: BlockDefinition[];
  nodeErrors: Set<string>;
  edgeErrors: Set<string>;
  runStatus: Map<string, RunStatus> | null;
  /** Блоки с проблемами схемы — подсвечиваются оранжевым. */
  nodeMarks?: Map<string, NodeMark>;
  /** Подсказка «Не выбран бот» на блоке открывает мастер подключения. */
  onMissingCredential?: (nodeId: string, field: string, credentialType: string) => void;
  onChange: (nodes: BlockFlowNode[], edges: Edge[]) => void;
  onHistoryChange?: (state: HistoryState) => void;
  /** Только смотреть (наблюдатель группы): выделять и двигать холст можно, менять схему — нет. */
  readOnly?: boolean;
  /** Совместная правка: выделения и правка блоков другими участниками. */
  remoteMarks?: EditorContextValue["remoteMarks"];
  /** Слои поверх схемы в её координатах (курсоры других). */
  overlay?: ReactNode;
  /** Где мышь на схеме (координаты схемы); null — ушла с холста. */
  onCursor?: (pos: { x: number; y: number } | null) => void;
};

type Snapshot = { nodes: BlockFlowNode[]; edges: Edge[] };

const snapshotKey = (s: Snapshot) => JSON.stringify(flowToGraph(s.nodes, s.edges));
// В истории — без выделения и служебных полей: отмена не должна «отменять» клик по блоку.
const cleanSnapshot = (s: Snapshot): Snapshot => ({
  nodes: s.nodes.map(({ id, type, position, data }) => ({ id, type, position: { ...position }, data })),
  edges: s.edges.map(({ id, source, target, sourceHandle }) => ({ id, source, target, sourceHandle })),
});

/** В режиме «только смотреть» из изменений холста пропускаем только выделение. */
function onSelectOnly<C extends { type: string }>(apply: (changes: C[]) => void) {
  return (changes: C[]) => apply(changes.filter((c) => c.type === "select"));
}

let memoryClipboard: Clip | null = null;
function readClipboard(): Clip | null {
  try {
    const raw = readStorage(CLIPBOARD_KEY);
    return raw ? (JSON.parse(raw) as Clip) : memoryClipboard;
  } catch {
    return memoryClipboard;
  }
}
function writeClipboard(clip: Clip) {
  memoryClipboard = clip;
  writeStorage(CLIPBOARD_KEY, JSON.stringify(clip));
}

/** Холст редактора: узлы, связи, порты, drag&drop из палитры. Требует ReactFlowProvider выше. */
export const FlowEditor = forwardRef<FlowEditorHandle, Props>(function FlowEditor(
  {
    initialGraph,
    blocks,
    nodeErrors,
    edgeErrors,
    runStatus,
    nodeMarks,
    onMissingCredential,
    onChange,
    onHistoryChange,
    readOnly = false,
    remoteMarks,
    overlay,
    onCursor,
  },
  ref,
) {
  const settings = useEditorSettings();
  // На телефоне мини-карта закрывает полэкрана.
  const compact = useMediaQuery("(max-width: 48em)");
  const colorScheme = useComputedColorScheme("dark");
  const initial = useMemo(() => graphToFlow(initialGraph), [initialGraph]);
  const [nodes, setNodes, onNodesChange] = useNodesState<BlockFlowNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges);
  const nodeIds = useRef(
    createIdGenerator(
      "n",
      initial.nodes.map((n) => n.id),
    ),
  );
  const noteIds = useRef(
    createIdGenerator(
      "note",
      initial.nodes.filter(isNote).map((n) => n.id),
    ),
  );
  const edgeIds = useRef(
    createIdGenerator(
      "e",
      initial.edges.map((e) => e.id),
    ),
  );
  const wrapper = useRef<HTMLDivElement>(null);
  const { screenToFlowPosition, getNode, getZoom, setCenter, fitView } = useReactFlow();
  const blockMap = useMemo(() => buildCatalog(blocks), [blocks]);

  // ── История отмены: снимок попадает в неё, когда правки «улеглись» ──
  const history = useRef<History<Snapshot>>(null as unknown as History<Snapshot>);
  if (!history.current) history.current = new History(cleanSnapshot(initial));
  const presentKey = useRef(snapshotKey(initial));
  const settleTimer = useRef<ReturnType<typeof setTimeout>>();
  const latest = useRef<Snapshot>({ nodes, edges });
  latest.current = { nodes, edges };
  const onHistoryRef = useRef(onHistoryChange);
  onHistoryRef.current = onHistoryChange;
  const notifyHistory = useCallback(
    () => onHistoryRef.current?.({ canUndo: history.current.canUndo, canRedo: history.current.canRedo }),
    [],
  );

  const commitHistory = useCallback(() => {
    clearTimeout(settleTimer.current);
    const key = snapshotKey(latest.current);
    if (key === presentKey.current) return;
    history.current.commit(cleanSnapshot(latest.current));
    presentKey.current = key;
    notifyHistory();
  }, [notifyHistory]);

  // Сообщаем наверх о каждом изменении (для автосохранения и панели настроек).
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  useEffect(() => {
    onChangeRef.current(nodes, edges);
    clearTimeout(settleTimer.current);
    // Пока блок тащат, не записываем: шаг истории — всё перетаскивание целиком.
    if (nodes.some((n) => n.dragging)) return;
    settleTimer.current = setTimeout(commitHistory, HISTORY_SETTLE_MS);
  }, [nodes, edges, commitHistory]);
  useEffect(() => () => clearTimeout(settleTimer.current), []);

  const restore = useCallback(
    (snap: Snapshot | null) => {
      if (!snap) return;
      presentKey.current = snapshotKey(snap);
      setNodes(snap.nodes.map((n) => ({ ...n, position: { ...n.position } })));
      setEdges(snap.edges.map((e) => ({ ...e })));
      nodeIds.current.observe(snap.nodes.map((n) => n.id));
      noteIds.current.observe(snap.nodes.filter(isNote).map((n) => n.id));
      edgeIds.current.observe(snap.edges.map((e) => e.id));
      notifyHistory();
    },
    [setNodes, setEdges, notifyHistory],
  );

  const createNode = useCallback(
    (def: BlockDefinition, position: { x: number; y: number }) => {
      // Триггеров может быть несколько, но не больше MAX_TRIGGERS (палитра тоже не даёт взять).
      const triggers = latest.current.nodes.filter(
        (n) => blockOf(blockMap, n.data.blockType, n.data.version)?.category === "trigger",
      ).length;
      if (def.category === "trigger" && triggers >= MAX_TRIGGERS) return;
      const settings = getDefaultFormState(validator, def.settings_schema as RJSFSchema, {}) as Record<
        string,
        unknown
      >;
      const node: BlockFlowNode = {
        id: nodeIds.current.next(),
        type: "block",
        position,
        data: { blockType: def.type, version: def.version, settings: settings ?? {} },
        selected: true,
      };
      setNodes((ns) => [...ns.map((n) => ({ ...n, selected: false })), node]);
      setEdges((es) => es.map((e) => ({ ...e, selected: false })));
    },
    [blockMap, setNodes, setEdges],
  );

  // ── Копирование и вставка ──
  const pasteCount = useRef(0);
  const insertClip = useCallback(
    (clip: Clip, offset: number): PasteResult => {
      const isTrigger = (n: BlockFlowNode) =>
        blockOf(blockMap, n.data.blockType, n.data.version)?.category === "trigger";
      // Триггеры сверх MAX_TRIGGERS не вставляем.
      let room = MAX_TRIGGERS - latest.current.nodes.filter(isTrigger).length;
      const kept = clip.nodes.filter((n) => !isTrigger(n) || room-- > 0);
      const skippedTrigger = kept.length < clip.nodes.length;
      const keptIds = new Set(kept.map((n) => n.id));
      const part: Clip = {
        nodes: kept,
        edges: clip.edges.filter((e) => keptIds.has(e.source) && keptIds.has(e.target)),
      };
      if (part.nodes.length === 0) return { pasted: 0, skippedTrigger };
      // Копия не ложится точно на другой блок (например, второй дубль того же блока).
      const free = freeOffset(part.nodes, latest.current.nodes, offset);
      const pasted = pasteClip(part, nodeIds.current.next, edgeIds.current.next, free);
      setNodes((ns) => [...ns.map((n) => ({ ...n, selected: false })), ...pasted.nodes]);
      setEdges((es) => [...es.map((e) => ({ ...e, selected: false })), ...pasted.edges]);
      return { pasted: pasted.nodes.length, skippedTrigger };
    },
    [blockMap, setNodes, setEdges],
  );

  const createNote = useCallback(
    (position: { x: number; y: number }) => {
      const note: BlockFlowNode = {
        id: noteIds.current.next(),
        type: "note",
        position,
        data: { blockType: NOTE_BLOCK_TYPE, version: 0, settings: { text: "" } },
        ...NOTE_SIZE,
        selected: true,
      };
      setNodes((ns) => [...ns.map((n) => ({ ...n, selected: false })), note]);
    },
    [setNodes],
  );

  const confirmDeleteNodes = useCallback(
    (del: BlockFlowNode[]) =>
      // Заметки удаляются без вопроса: в них нет настроек и связей.
      del.every(isNote)
        ? Promise.resolve(true)
        : confirmAction({
            title:
              del.length === 1
                ? `Удалить блок «${nodeLabel(del[0].id, latest.current.nodes, blockMap)}»?`
                : `Удалить блоки (${del.length})?`,
            message: "Связи с этими блоками тоже удалятся.",
            confirmLabel: "Удалить",
            skipKey: DELETE_BLOCK_SKIP_KEY,
          }),
    [blockMap],
  );

  const removeNodes = useCallback(
    (ids: Set<string>, edgeIdsToDrop: Set<string> = new Set()) => {
      setNodes((ns) => ns.filter((n) => !ids.has(n.id)));
      setEdges((es) =>
        es.filter((e) => !ids.has(e.source) && !ids.has(e.target) && !edgeIdsToDrop.has(e.id)),
      );
    },
    [setNodes, setEdges],
  );

  useImperativeHandle(
    ref,
    () => ({
      addBlock: (def) => {
        const rect = wrapper.current?.getBoundingClientRect();
        const center = rect
          ? screenToFlowPosition({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 3 })
          : { x: 100, y: 100 };
        createNode(def, { x: center.x - 90 + Math.random() * 40, y: center.y + Math.random() * 40 });
      },
      addNote: () => {
        const rect = wrapper.current?.getBoundingClientRect();
        const center = rect
          ? screenToFlowPosition({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 3 })
          : { x: 100, y: 100 };
        createNote({ x: center.x - NOTE_SIZE.width / 2, y: center.y });
      },
      updateSettings: (nodeId, settings) =>
        setNodes((ns) => ns.map((n) => (n.id === nodeId ? { ...n, data: { ...n.data, settings } } : n))),
      changeBlock: (nodeId, def, given) => {
        const node = latest.current.nodes.find((n) => n.id === nodeId);
        const from = node && blockOf(blockMap, node.data.blockType, node.data.version);
        if (!node || !from) return;
        const settings = given ?? carrySettings(from, node.data.settings, def);
        const before = portsOf(from, node.data.settings);
        setNodes((ns) =>
          ns.map((n) =>
            n.id === nodeId
              ? { ...n, data: { ...n.data, blockType: def.type, version: def.version, settings } }
              : n,
          ),
        );
        setEdges((es) => rewireEdges(nodeId, es, before, portsOf(def, settings)));
      },
      updateTitle: (nodeId, title) =>
        setNodes((ns) =>
          ns.map((n) => (n.id === nodeId ? { ...n, data: { ...n.data, title: title || undefined } } : n)),
        ),
      deleteNode: (nodeId) => removeNodes(new Set([nodeId])),
      deleteEdge: (edgeId) => setEdges((es) => es.filter((e) => e.id !== edgeId)),
      undo: () => {
        commitHistory();
        restore(history.current.undo());
      },
      redo: () => {
        commitHistory();
        restore(history.current.redo());
      },
      copy: () => {
        const clip = copySelection(latest.current.nodes, latest.current.edges);
        if (!clip) return false;
        writeClipboard(clip);
        pasteCount.current = 0;
        return true;
      },
      paste: () => {
        const clip = readClipboard();
        if (!clip) return { pasted: 0, skippedTrigger: false };
        pasteCount.current += 1;
        return insertClip(clip, PASTE_OFFSET * pasteCount.current);
      },
      duplicate: () => {
        const clip = copySelection(latest.current.nodes, latest.current.edges);
        return clip ? insertClip(clip, PASTE_OFFSET) : { pasted: 0, skippedTrigger: false };
      },
      deleteSelected: async () => {
        const { nodes: ns, edges: es } = latest.current;
        const del = ns.filter((n) => n.selected);
        const delEdges = new Set(es.filter((e) => e.selected).map((e) => e.id));
        if (del.length > 0 && !(await confirmDeleteNodes(del))) return;
        removeNodes(new Set(del.map((n) => n.id)), delEdges);
      },
      selectNode: (nodeId) => {
        setNodes((ns) => ns.map((n) => ({ ...n, selected: n.id === nodeId })));
        setEdges((es) => es.map((e) => ({ ...e, selected: false })));
        // Блок может быть далеко за краем экрана: перевести вид на него и подсветить.
        const node = getNode(nodeId);
        if (!node) return;
        const width = node.measured?.width ?? 200;
        const height = node.measured?.height ?? 60;
        void setCenter(node.position.x + width / 2, node.position.y + height / 2, {
          zoom: Math.max(getZoom(), 0.8),
          duration: 400,
        });
        const el = wrapper.current?.querySelector(`.react-flow__node[data-id="${CSS.escape(nodeId)}"]`);
        if (el) {
          el.classList.remove("aa-node-flash");
          void (el as HTMLElement).offsetWidth; // перезапуск анимации
          el.classList.add("aa-node-flash");
          window.setTimeout(() => el.classList.remove("aa-node-flash"), FLASH_MS);
        }
      },
      applyRemote: (graph) => {
        const f = graphToFlow(graph);
        nodeIds.current.observe(f.nodes.map((n) => n.id));
        noteIds.current.observe(f.nodes.filter(isNote).map((n) => n.id));
        edgeIds.current.observe(f.edges.map((e) => e.id));
        setNodes((cur) => {
          const old = new Map(cur.map((n) => [n.id, n]));
          return f.nodes.map((n) => {
            const o = old.get(n.id);
            return o ? ({ ...o, ...n, selected: o.selected, measured: o.measured } as typeof n) : n;
          });
        });
        setEdges((cur) => {
          const selected = new Set(cur.filter((e) => e.selected).map((e) => e.id));
          return f.edges.map((e) => ({ ...e, selected: selected.has(e.id) }));
        });
      },
      replaceGraph: (graph) => {
        commitHistory();
        const f = graphToFlow(graph);
        nodeIds.current.observe(f.nodes.map((n) => n.id));
        noteIds.current.observe(f.nodes.filter(isNote).map((n) => n.id));
        edgeIds.current.observe(f.edges.map((e) => e.id));
        setNodes(f.nodes);
        setEdges(f.edges);
      },
      autoLayout: () => {
        const blocksOnly = latest.current.nodes.filter((n) => !isNote(n));
        if (blocksOnly.length === 0) return;
        commitHistory();
        const origin = {
          x: Math.min(...blocksOnly.map((n) => n.position.x)),
          y: Math.min(...blocksOnly.map((n) => n.position.y)),
        };
        const positions = layoutPositions(
          blocksOnly.map((n) => ({ id: n.id, width: n.measured?.width, height: n.measured?.height })),
          latest.current.edges.map((e) => ({ source: e.source, target: e.target, port: e.sourceHandle })),
          origin,
        );
        setNodes((ns) => ns.map((n) => (positions.has(n.id) ? { ...n, position: positions.get(n.id)! } : n)));
        window.requestAnimationFrame(() => void fitView({ duration: 300, maxZoom: 1 }));
      },
    }),
    [
      blockMap,
      createNode,
      createNote,
      screenToFlowPosition,
      setNodes,
      setEdges,
      commitHistory,
      restore,
      insertClip,
      confirmDeleteNodes,
      removeNodes,
      getNode,
      getZoom,
      setCenter,
      fitView,
    ],
  );

  const onConnect = useCallback(
    (c: Connection) => {
      const nextEdges = addEdge({ ...c, id: edgeIds.current.next() }, latest.current.edges);
      setEdges(nextEdges);
      // Подключённый блок и следующие за ним: пустое обязательное поле фото/чата получает
      // единственный подходящий вариант из предыдущих блоков.
      const filled = new Map<string, Record<string, unknown>>();
      for (const id of downstreamNodeIds(c.target, nextEdges)) {
        const s = autofillSettings(id, latest.current.nodes, nextEdges, blockMap);
        if (s) filled.set(id, s);
      }
      if (filled.size)
        setNodes((ns) =>
          ns.map((n) => (filled.has(n.id) ? { ...n, data: { ...n.data, settings: filled.get(n.id)! } } : n)),
        );
    },
    [setEdges, setNodes, blockMap],
  );

  const isValidConnection = useCallback(
    (c: Connection | Edge) =>
      c.source !== c.target &&
      !edges.some(
        (e) =>
          e.source === c.source &&
          e.target === c.target &&
          (e.sourceHandle ?? null) === (c.sourceHandle ?? null),
      ),
    [edges],
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      const type = e.dataTransfer.getData(DND_TYPE);
      const pos = screenToFlowPosition({ x: e.clientX, y: e.clientY });
      if (type === NOTE_TYPE) return createNote({ x: pos.x - 40, y: pos.y - 20 });
      const def = blockMap.get(type);
      if (!def) return;
      createNode(def, { x: pos.x - 90, y: pos.y - 20 });
    },
    [blockMap, createNode, createNote, screenToFlowPosition],
  );

  const onBeforeDelete = useCallback(
    async ({ nodes: del }: { nodes: BlockFlowNode[]; edges: Edge[] }) =>
      del.length === 0 ? true : confirmDeleteNodes(del),
    [confirmDeleteNodes],
  );

  // Что идёт по связям — зависит от настроек и связей, а не от положения блоков (перетаскивание).
  const flowKey = JSON.stringify([
    nodes.map((n) => [n.id, n.data.blockType, n.data.version, n.data.settings, n.data.title]),
    edges.map((e) => [e.id, e.source, e.target]),
  ]);
  const flows = useMemo(
    () => new Map(edges.map((e) => [e.id, edgeFlow(e, nodes, edges, blockMap)])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [flowKey, blockMap],
  );
  const takes = useMemo(
    () => new Map(nodes.map((n) => [n.id, nodeTakes(n, nodes, blockMap)])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [flowKey, blockMap],
  );
  const summaries = useMemo(() => {
    const describe = describeTemplateFor(nodes, blockMap);
    const chip = (nodeId: string, path: string) => describe(nodeId, path, "").label;
    return new Map(nodes.map((n) => [n.id, summaryOf(n.data.blockType, n.data.settings, chip)]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flowKey, blockMap]);
  const onSplit = useCallback(
    (nodeId: string) => {
      const next = applySplit(nodeId, latest.current.nodes, latest.current.edges, blockMap, {
        node: () => nodeIds.current.next(),
        edge: () => edgeIds.current.next(),
      });
      if (!next) return;
      setNodes(next.nodes);
      setEdges(next.edges);
    },
    [blockMap, setNodes, setEdges],
  );
  const ctx = useMemo(
    () => ({
      blocks: blockMap,
      nodeErrors,
      runStatus,
      nodeMarks,
      onMissingCredential,
      nodeTakes: takes,
      nodeSummaries: summaries,
      // Просмотр запуска (нет onMissingCredential) — только чтение, без кнопок правки.
      onSplit: onMissingCredential ? onSplit : undefined,
      remoteMarks,
    }),
    [blockMap, nodeErrors, runStatus, nodeMarks, onMissingCredential, takes, summaries, onSplit, remoteMarks],
  );
  const styledEdges = useMemo(
    () =>
      edges.map((e): DataEdgeType => {
        const source = nodes.find((n) => n.id === e.source);
        const sourceDef = source && blockOf(blockMap, source.data.blockType, source.data.version);
        const port = source && sourceDef ? portsOf(sourceDef, source.data.settings) : undefined;
        const portLabel =
          port && port.length > 1 ? port.find((p) => p.id === e.sourceHandle)?.title : undefined;
        const cls = [
          edgeErrors.has(e.id) && "aa-edge--error",
          runStatus &&
            (runStatus.has(e.source) && runStatus.has(e.target) ? "aa-edge--passed" : "aa-edge--idle"),
        ]
          .filter(Boolean)
          .join(" ");
        return {
          ...e,
          className: cls || undefined,
          type: "data",
          data: { pathType: settings.edgeStyle, portLabel, flow: flows.get(e.id) },
        };
      }),
    [edges, nodes, blockMap, edgeErrors, runStatus, settings.edgeStyle, flows],
  );

  return (
    <EditorContext.Provider value={ctx}>
      <div
        ref={wrapper}
        style={{ width: "100%", height: "100%" }}
        onDragOver={(e) => e.preventDefault()}
        onDrop={readOnly ? undefined : onDrop}
        onMouseMove={
          onCursor ? (e) => onCursor(screenToFlowPosition({ x: e.clientX, y: e.clientY })) : undefined
        }
        onMouseLeave={onCursor ? () => onCursor(null) : undefined}
      >
        <ReactFlow
          colorMode={colorScheme}
          proOptions={{ hideAttribution: true }}
          nodes={nodes}
          edges={styledEdges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodesChange={readOnly ? onSelectOnly(onNodesChange) : onNodesChange}
          onEdgesChange={readOnly ? onSelectOnly(onEdgesChange) : onEdgesChange}
          onConnect={readOnly ? undefined : onConnect}
          nodesDraggable={!readOnly}
          nodesConnectable={!readOnly}
          isValidConnection={isValidConnection}
          onBeforeDelete={onBeforeDelete}
          deleteKeyCode={readOnly ? null : ["Delete", "Backspace"]}
          fitView
          fitViewOptions={{ maxZoom: 1 }}
          snapToGrid={settings.snapToGrid}
          snapGrid={[20, 20]}
          zoomOnPinch
          panOnDrag
        >
          <CanvasBackground />
          {overlay}
          <Controls showInteractive={false} />
          {settings.minimap && !compact && <MiniMap pannable zoomable />}
        </ReactFlow>
      </div>
    </EditorContext.Provider>
  );
});
