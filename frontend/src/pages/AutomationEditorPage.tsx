import { AssistantPanel } from "../features/assistant/AssistantPanel";
import { useEditorSettings } from "../features/flow-editor/editorSettings";
import { blockOf, buildCatalog, latestBlocks } from "../features/flow-editor/blockCatalog";
import {
  ActionIcon,
  Divider,
  Indicator,
  Drawer,
  Menu,
  Popover,
  UnstyledButton,
  Alert,
  Anchor,
  Box,
  Button,
  Badge,
  Center,
  CloseButton,
  Group,
  Paper,
  Stack,
  Switch,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { useDisclosure, useHotkeys, useMediaQuery } from "@mantine/hooks";
import { modals } from "@mantine/modals";
import { notifications } from "@mantine/notifications";
import { ReactFlowProvider, type Edge } from "@xyflow/react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { graphErrors, isApiError, userMessage, type GraphErrors } from "../api/errors";
import {
  useAutomation,
  useAutomationVersion,
  usePublish,
  useSetAutomationActive,
  useTestRun,
} from "../api/queries/automations";
import { useBlocks } from "../api/queries/blocks";
import { isRunning, useExecution, useExecutions } from "../api/queries/executions";
import type { Automation, AutomationVersionDetail, BlockDefinition, Credential, Graph } from "../api/types";
import { confirmAction } from "../components/ConfirmDialog";
import { ErrorState } from "../components/ErrorState";
import { Loader } from "../components/Loader";
import { StatusBadge } from "../components/StatusBadge";
import { SettingsPanel } from "../features/block-settings/SettingsPanel";
import { runStatusFromSteps } from "../features/execution-view/runStatus";
import { RunErrorText, StepsList } from "../features/execution-view/StepsList";
import {
  FlowEditor,
  type FlowEditorHandle,
  type HistoryState,
  type PasteResult,
} from "../features/flow-editor/FlowEditor";
import {
  flowToGraph,
  graphToFlow,
  structureKey,
  type BlockFlowNode,
} from "../features/flow-editor/graphConvert";
import type { NodeMark } from "../features/flow-editor/EditorContext";
import { Palette } from "../features/flow-editor/Palette";
import { nodeLabel } from "../features/flow-editor/selection";
import { MAX_TRIGGERS, validateGraph } from "../features/flow-editor/validateGraph";
import { layoutGraph } from "../features/flow-editor/autoLayout";
import { VersionsDrawer } from "../features/versions/VersionsDrawer";
import { SaveIcon, SaveIndicator } from "../features/flow-editor/SaveIndicator";
import { SidePanel } from "../features/flow-editor/SidePanel";
import { TestRunModal } from "../features/flow-editor/TestRunModal";
import { ShareTemplateModal } from "../features/templates/ShareTemplateModal";
import { useAutosave } from "../features/flow-editor/useAutosave";
import { AutomationInfoModal } from "./AutomationInfoModal";
import { useRememberOpened } from "../app/recentAutomations";
import { lockPageGestures } from "../lib/mobileViewport";
import { markTestRunDone } from "../features/onboarding/onboarding";
import { formatDuration } from "../lib/format";
import { withHotkey } from "../lib/hotkeys";
import { readStorage, writeStorage } from "../lib/storage";
import { Icon } from "../components/Icon";
import { useCredentials } from "../api/queries/credentials";
import { AskOwnerModal } from "../features/credentials/AskOwnerButton";
import { CredentialWizardModal } from "../features/credentials/CredentialWizardModal";
import { setSpace } from "../app/space";
import { PresenceAvatars, RemoteCursors } from "../features/collab/Presence";
import { SharedDraft } from "../features/collab/shared";
import { useCollab } from "../features/collab/useCollab";

const EMPTY_ERRORS: GraphErrors = { nodes: {}, edges: {}, graph: [] };

export function AutomationEditorPage() {
  const { id } = useParams<{ id: string }>();
  const automation = useAutomation(id);
  const blocks = useBlocks();
  // Меняется после «Обновить» при конфликте — редактор пересоздаётся со свежим черновиком.
  const [reloadKey, setReloadKey] = useState(0);
  const { refetch } = automation;
  const reload = useCallback(async () => {
    await refetch();
    setReloadKey((k) => k + 1);
  }, [refetch]);

  // «Недавние» в меню: открытую запоминаем на сервере (удалённые и чужие он отсекает сам).
  const openedName = automation.data?.name;
  // Пространство — то, где лежит автоматизация: в блоках видны подключения именно его.
  const openedGroup = automation.data?.group_id;
  useEffect(() => {
    if (openedGroup !== undefined) setSpace(openedGroup ?? null);
  }, [openedGroup]);
  useRememberOpened(id, !!openedName);
  useEffect(() => lockPageGestures(), []);

  if (automation.isPending || blocks.isPending) return <Loader />;
  if (automation.isError || blocks.isError) {
    const error = automation.error ?? blocks.error;
    return (
      <Box p="md">
        <ErrorState
          error={error}
          title={
            isApiError(error) && error.status === 404
              ? "Автоматизация не найдена"
              : "Не удалось открыть редактор"
          }
          onRetry={() => {
            automation.refetch();
            blocks.refetch();
          }}
        />
        <Anchor component={Link} to="/automations" size="sm" mt="sm" display="block">
          ← К списку
        </Anchor>
      </Box>
    );
  }

  return (
    <Editor
      key={`${automation.data.id}-${reloadKey}`}
      automation={automation.data}
      blocks={blocks.data}
      onReload={reload}
    />
  );
}

/** Свёрнута ли панель редактора; без сохранённого выбора на узком экране панели свёрнуты. */
function usePanelCollapsed(key: string) {
  const [collapsed, setCollapsed] = useState(() => {
    const saved = readStorage(key);
    if (saved !== null) return saved === "1";
    return typeof window !== "undefined" && window.innerWidth < 1100;
  });
  const toggle = useCallback(
    (next?: boolean) =>
      setCollapsed((c) => {
        const v = next ?? !c;
        writeStorage(key, v ? "1" : "0");
        return v;
      }),
    [key],
  );
  return [collapsed, toggle] as const;
}

/** Скачать черновик файлом, чтобы не потерять правки при конфликте. */
function downloadGraph(name: string, graph: Graph) {
  const blob = new Blob([JSON.stringify(graph, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name.replace(/[\\/:*?"<>|]+/g, "_") || "automation"}-моя-версия.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// Горячие клавиши не срабатывают, пока открыто модальное окно.
// (.mantine-Modal-root висит в DOM и закрытым, поэтому смотрим на сам диалог.)
const modalOpen = () => !!document.querySelector('[role="dialog"]');

function Editor({
  automation,
  blocks,
  onReload,
}: {
  automation: Automation;
  blocks: BlockDefinition[];
  onReload: () => void;
}) {
  const editorRef = useRef<FlowEditorHandle>(null);
  // Черновик приводим к тому же виду, что даёт flowToGraph, чтобы открытие схемы не считалось изменением.
  const [initialDraft] = useState(() => {
    const f = graphToFlow(automation.draft.graph);
    return { ...automation.draft, graph: flowToGraph(f.nodes, f.edges) };
  });
  const [flowState, setFlow] = useState<{ nodes: BlockFlowNode[]; edges: Edge[] } | null>(null);
  const flow = flowState ?? { nodes: [], edges: [] };
  const graph = useMemo(
    () => (flowState ? flowToGraph(flowState.nodes, flowState.edges) : initialDraft.graph),
    [flowState, initialDraft],
  );
  // Групповая автоматизация правится вместе через Yjs — черновик пишет сервер, а не автосохранение.
  const autosave = useAutosave(automation.id, initialDraft, graph, !automation.group_id);
  const [errors, setErrors] = useState<GraphErrors>(EMPTY_ERRORS);
  const publish = usePublish(automation.id);
  const setActive = useSetAutomationActive();
  const testRun = useTestRun(automation.id);
  const [testOpened, setTestOpened] = useState(false);
  const [executionId, setExecutionId] = useState<string | null>(null);
  const execution = useExecution(executionId);
  // Примеры значений в списке данных: текущий тестовый запуск, иначе последний запуск автоматизации.
  const lastRun = useExecutions({ automation_id: automation.id, limit: 1 });
  const sampleRun = useExecution(executionId ?? lastRun.data?.items[0]?.id);
  const runOutputs = useMemo(
    () =>
      sampleRun.data ? Object.fromEntries(sampleRun.data.steps.map((s) => [s.node_id, s.output])) : undefined,
    [sampleRun.data],
  );
  const blockMap = useMemo(() => buildCatalog(blocks), [blocks]);
  const paletteBlocks = useMemo(() => latestBlocks(blocks), [blocks]);
  const [history, setHistory] = useState<HistoryState>({ canUndo: false, canRedo: false });
  const [paletteCollapsed, togglePalette] = usePanelCollapsed("af.editor.paletteCollapsed");
  const [settingsCollapsed, toggleSettings] = usePanelCollapsed("af.editor.settingsCollapsed");

  // «Есть что публиковать» = суть черновика отличается от последней версии.
  // Положение блоков не учитываем: перетаскивание — не изменение.
  const latestVersion = useAutomationVersion(automation.id, automation.latest_version);
  const [justPublished, setJustPublished] = useState<string | null>(null);
  const structure = useMemo(() => structureKey(graph), [graph]);
  const publishedStructure =
    justPublished ?? (latestVersion.data ? structureKey(latestVersion.data.graph) : null);
  const hasUnpublished = !automation.latest_version
    ? true
    : publishedStructure === null
      ? automation.has_unpublished_changes
      : structure !== publishedStructure;

  const nodeErrorSet = useMemo(() => new Set(Object.keys(errors.nodes)), [errors]);
  const edgeErrorSet = useMemo(() => new Set(Object.keys(errors.edges)), [errors]);
  const runStatus = useMemo(
    () => (execution.data ? runStatusFromSteps(execution.data.steps) : null),
    [execution.data],
  );
  // Р6: executor пишет, почему триггер включённой автоматизации не срабатывает.
  const triggerError = automation.status === "active" ? automation.trigger_error : null;
  // Триггеры схемы (их может быть несколько): тестовый запуск выбирает, с какого начать.
  const triggers = useMemo(
    () =>
      flow.nodes.flatMap((n) => {
        const def = blockOf(blockMap, n.data.blockType, n.data.version);
        return def?.category === "trigger"
          ? [{ nodeId: n.id, def, label: nodeLabel(n.id, flow.nodes, blockMap) }]
          : [];
      }),
    [flow.nodes, blockMap],
  );

  const onFlowChange = useCallback((nodes: BlockFlowNode[], edges: Edge[]) => setFlow({ nodes, edges }), []);

  const onSettingsChange = (nodeId: string, settings: Record<string, unknown>) => {
    editorRef.current?.updateSettings(nodeId, settings);
  };

  // Публикация сразу включает автоматизацию: опубликовал — работает.
  const onPublish = async () => {
    setErrors(EMPTY_ERRORS);
    // Совместная правка: публикуется состояние на момент нажатия — предупредим, если кто-то печатает.
    const busy = collab.peers.filter((p) => p.editing).map((p) => p.name);
    if (shared && (busy.length > 0 || Date.now() - shared.lastRemoteAt < 3000)) {
      const ok = await confirmAction({
        title: "Сейчас схему правят",
        message: `${busy.length ? busy.join(", ") + " правит блок. " : ""}Опубликовать то, что есть на этот момент?`,
        confirmLabel: "Опубликовать",
        danger: false,
      });
      if (!ok) return;
    }
    if (!(await autosave.flush())) {
      notifications.show({ color: "red", message: "Сначала нужно сохранить черновик" });
      return;
    }
    const publishedGraph = structure;
    publish.mutate(undefined, {
      onSuccess: (v) => {
        setJustPublished(publishedGraph);
        if (automation.status === "active") {
          notifications.show({
            color: "green",
            title: "Опубликовано",
            message: `Работает версия ${v.version}`,
          });
          return;
        }
        setActive.mutate(
          { id: automation.id, active: true },
          {
            onSuccess: () =>
              notifications.show({
                color: "green",
                title: "Опубликовано и включено",
                message: `Работает версия ${v.version}`,
              }),
            onError: (e) =>
              notifications.show({
                color: "yellow",
                title: `Версия ${v.version} опубликована, но не включилась`,
                message: userMessage(e),
              }),
          },
        );
      },
      onError: (e) => {
        if (isApiError(e) && e.details.length > 0) {
          setErrors(graphErrors(e.details));
          notifications.show({
            color: "red",
            title: "Есть ошибки в схеме",
            message: "Блоки с ошибками подсвечены красным.",
          });
        } else if (!(isApiError(e) && e.isServerError)) {
          notifications.show({ color: "red", title: "Не опубликовано", message: userMessage(e) });
        }
      },
    });
  };

  const onToggleActive = async (next: boolean) => {
    if (!next) {
      const ok = await confirmAction({
        title: "Выключить автоматизацию?",
        message: "Она перестанет реагировать на события.",
        confirmLabel: "Выключить",
      });
      if (!ok) return;
    }
    setActive.mutate(
      { id: automation.id, active: next },
      {
        onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
      },
    );
  };

  const onRun = async (payload: Record<string, unknown>, triggerNodeId: string | null) => {
    if (!(await autosave.flush())) return;
    testRun.mutate(
      { source: "draft", version: null, trigger_payload: payload, trigger_node_id: triggerNodeId },
      {
        onSuccess: (r) => {
          setTestOpened(false);
          setExecutionId(r.execution_id);
          markTestRunDone();
          toggleSettings(false);
        },
      },
    );
  };

  const saveNow = async () => {
    if (await autosave.flush()) notifications.show({ color: "green", message: "Черновик сохранён" });
  };

  const reportPaste = (r: PasteResult) => {
    if (r.skippedTrigger)
      notifications.show({
        color: "yellow",
        message: `Часть триггеров не вставлена: на схеме их не больше ${MAX_TRIGGERS}.`,
      });
  };

  const isConflict = autosave.state === "conflict";
  // Наблюдатель группы: схема, настройки и запуски видны, менять нельзя (сервер тоже не даст).
  // Групповая автоматизация: комната совместной правки — кто здесь, курсоры, выделения.
  const groupId = automation.group_id;
  const [sharedHistory, setSharedHistory] = useState<HistoryState>({ canUndo: false, canRedo: false });
  const [synced, setSynced] = useState(false);
  const shared = useMemo(
    () =>
      groupId
        ? new SharedDraft({
            onRemote: (g) => {
              setSynced(true);
              editorRef.current?.applyRemote(g);
            },
            onHistory: (canUndo, canRedo) => setSharedHistory({ canUndo, canRedo }),
            onDeletedMine: (node, by) => {
              const id = `deleted-${node.id}`;
              notifications.show({
                id,
                color: "orange",
                autoClose: 10_000,
                title: `Блок удалил(а) ${by}`,
                message: (
                  <Button
                    size="xs"
                    variant="light"
                    onClick={() => {
                      sharedRef.current?.restore(node);
                      notifications.hide(id);
                    }}
                  >
                    Вернуть
                  </Button>
                ),
              });
            },
          })
        : null,
    [groupId],
  );
  const sharedRef = useRef(shared);
  sharedRef.current = shared;
  useEffect(() => () => shared?.destroy(), [shared]);
  const collab = useCollab(automation.id, !!groupId, {
    onOnline: () => shared?.online(),
    onSync: (u, sv) => shared?.sync(u, sv),
    onUpdate: (u, by) => shared?.remote(u, by),
    onPublished: (by, version) =>
      notifications.show({ color: "blue", message: `${by} опубликовал(а) версию ${version}` }),
    onKick: (reason) =>
      notifications.show({
        color: "red",
        title: "Совместная правка закрыта",
        message: reason === "deleted" ? "Автоматизацию удалили." : "У вас больше нет доступа к этой группе.",
      }),
  });
  useEffect(() => shared?.attach(collab.client), [shared, collab.client]);
  // Роль могли понизить прямо сейчас — сервер сообщает её в комнату. До первой синхронизации
  // групповую схему не правим: иначе правки разойдутся с документом.
  const isViewer = (collab.me?.role ?? automation.my_role) === "viewer";
  const readOnly = isViewer || (!!groupId && !synced);
  const selectedIds = flow.nodes.filter((n) => n.selected).map((n) => n.id);
  const selectedKey = selectedIds.join(",");
  useEffect(() => {
    const ids = selectedKey ? selectedKey.split(",") : [];
    // Правит тот, у кого открыты настройки одного блока.
    const editing = ids.length === 1 && !readOnly ? ids[0] : null;
    if (shared) shared.editing = editing;
    collab.client?.setAware({ selection: ids, editing });
  }, [collab.client, selectedKey, readOnly, shared]);
  // Свои правки на холсте — в общий документ.
  useEffect(() => {
    if (shared && flowState && !readOnly) shared.local(graph);
  }, [shared, flowState, graph, readOnly]);
  const undo = () => (shared ? shared.undo.undo() : editorRef.current?.undo());
  const redo = () => (shared ? shared.undo.redo() : editorRef.current?.redo());
  const align = () => editorRef.current?.autoLayout();
  const historyState = shared ? sharedHistory : history;
  const onCursor = useCallback(
    (cursor: { x: number; y: number } | null) => collab.client?.setAware({ cursor }),
    [collab.client],
  );
  const [infoOpened, info] = useDisclosure(false);
  const [shareOpened, shareModal] = useDisclosure(false);
  const downloadMine = () => downloadGraph(automation.name, graph);

  useHotkeys(
    (
      [
        ["mod+Z", undo],
        ["mod+shift+Z", redo],
        ["mod+Y", redo],
        ["mod+D", () => reportPaste(editorRef.current?.duplicate() ?? { pasted: 0, skippedTrigger: false })],
        ["mod+V", () => reportPaste(editorRef.current?.paste() ?? { pasted: 0, skippedTrigger: false })],
        ["mod+S", saveNow],
        ["shift+L", align],
        ["mod+Enter", () => setTestOpened(true)],
      ] as const
    )
      .map(
        ([combo, run]) =>
          [
            combo,
            (e: KeyboardEvent) => {
              if (modalOpen() || readOnly) return;
              e.preventDefault();
              run();
            },
            { preventDefault: false, usePhysicalKeys: true },
          ] as [string, (e: KeyboardEvent) => void, { preventDefault: boolean; usePhysicalKeys: boolean }],
      )
      .concat([
        [
          "mod+C",
          (e: KeyboardEvent) => {
            // Выделенный текст копируем как обычно, а не блоки.
            if (modalOpen() || window.getSelection()?.toString()) return;
            if (editorRef.current?.copy()) e.preventDefault();
          },
          { preventDefault: false, usePhysicalKeys: true },
        ],
      ]),
  );

  // Настоящий конфликт (см. useAutosave): не перезаписываем молча, а спрашиваем — один раз.
  // После «Не сейчас» остаётся только плашка с кнопкой «Обновить».
  const conflictAsked = useRef(false);
  useEffect(() => {
    if (!isConflict || conflictAsked.current) return;
    conflictAsked.current = true;
    modals.openConfirmModal({
      title: "Схема была изменена",
      centered: true,
      children: (
        <Stack gap="sm">
          <Text size="sm">
            Эту схему изменили в другой вкладке. Обновить её? Ваши последние изменения здесь не сохранятся —
            перед обновлением их можно скачать файлом.
          </Text>
          <Button variant="light" color="orange" onClick={downloadMine}>
            Скачать мою версию (JSON)
          </Button>
        </Stack>
      ),
      labels: { confirm: "Обновить", cancel: "Не сейчас" },
      onConfirm: onReload,
    });
    // Окно — один раз при переходе в конфликт; downloadMine берёт схему на этот момент.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isConflict, onReload]);

  // ── Проблемы схемы: те же правила, что проверяет сервер при публикации, но сразу ──
  const labelOf = useCallback((id: string) => nodeLabel(id, flow.nodes, blockMap), [flow.nodes, blockMap]);
  const problems = useMemo(
    () => (flowState ? validateGraph(graph, blockMap, labelOf) : []),
    // Перетаскивание блоков проблем не меняет — пересчитываем по «сути» схемы.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [structure, blockMap],
  );
  const nodeMarks = useMemo(
    () => new Map<string, NodeMark>(problems.filter((p) => p.nodeId).map((p) => [p.nodeId!, "warn"])),
    [problems],
  );

  const isMobile = !!useMediaQuery("(max-width: 48em)");
  // Уже 1024 px — инструменты уходят в «⋯» (ТЗ «удобство», п. 3).
  const compact = !!useMediaQuery("(max-width: 64em)");
  const [mobilePanel, setMobilePanel] = useState<"palette" | "settings" | null>(null);
  const [versionsOpened, setVersionsOpened] = useState(false);
  const [assistantOpened, setAssistantOpened] = useState(false);
  const editorSettings = useEditorSettings();
  const selectedNodes = flow.nodes.filter((n) => n.selected);

  const focusNode = (nodeId: string) => {
    editorRef.current?.selectNode(nodeId);
    setExecutionId(null);
    if (isMobile) setMobilePanel("settings");
    else toggleSettings(false);
  };

  // Подсказка «Не выбран бот» на блоке: есть подключения этого типа — открываем блок, чтобы выбрать;
  // нет — сразу мастер, а созданное подключение ставим в поле блока.
  const allCredentials = useCredentials();
  const [credentialFor, setCredentialFor] = useState<{ nodeId: string; field: string; type: string } | null>(
    null,
  );
  const missingRef = useRef<(nodeId: string, field: string, type: string) => void>(() => {});
  missingRef.current = (nodeId, field, type) => {
    if (allCredentials.data?.some((c) => c.type === type)) focusNode(nodeId);
    else setCredentialFor({ nodeId, field, type });
  };
  const onMissingCredential = useCallback(
    (nodeId: string, field: string, type: string) => missingRef.current(nodeId, field, type),
    [],
  );
  const onCredentialCreated = (c: Credential) => {
    const node = credentialFor && flow.nodes.find((n) => n.id === credentialFor.nodeId);
    if (node && credentialFor)
      editorRef.current?.updateSettings(node.id, { ...node.data.settings, [credentialFor.field]: c.id });
  };

  const blockedReason: ReactNode = isConflict ? (
    "Схема изменена в другой вкладке — сначала обновите её"
  ) : problems.length > 0 ? (
    <Stack gap={2}>
      <Text size="sm" fw={600}>
        Нельзя опубликовать, пока не исправлено:
      </Text>
      {problems.slice(0, 6).map((p, i) => (
        <Text key={i} size="xs">
          • {p.message}
        </Text>
      ))}
      {problems.length > 6 && <Text size="xs">…и ещё {problems.length - 6}</Text>}
    </Stack>
  ) : !hasUnpublished ? (
    "Нет неопубликованных изменений"
  ) : null;
  const publishLabel =
    blockedReason ??
    (automation.status === "active" ? "Опубликовать новую версию" : "Опубликовать и сразу включить");

  const publishButton = readOnly ? (
    <Tooltip
      label={
        isViewer
          ? "Вы наблюдатель в группе: схему можно только смотреть"
          : "Ждём подключения к совместной правке"
      }
      withArrow
    >
      <Badge variant="light" color="gray" size="lg">
        {isViewer ? "Только просмотр" : "Подключение…"}
      </Badge>
    </Tooltip>
  ) : (
    <Tooltip label={publishLabel} multiline w={problems.length > 0 ? 360 : undefined} withArrow>
      {/* Отключённая кнопка не получает наведение — подсказку вешаем на обёртку. */}
      <span style={{ display: "inline-block" }}>
        <Button
          onClick={onPublish}
          loading={publish.isPending || setActive.isPending}
          disabled={!!blockedReason}
          size={isMobile ? "xs" : "sm"}
        >
          Опубликовать
        </Button>
      </span>
    </Tooltip>
  );

  const problemsList = (
    <Stack gap={4} maw={360}>
      {problems.map((p, i) => (
        <UnstyledButton
          key={i}
          className="af-problem"
          onClick={() => p.nodeId && focusNode(p.nodeId)}
          disabled={!p.nodeId}
        >
          <Text size="sm">{p.message}</Text>
        </UnstyledButton>
      ))}
    </Stack>
  );

  const problemsButton =
    problems.length > 0 ? (
      <Popover position="bottom-end" withArrow shadow="md">
        <Popover.Target>
          <Button
            variant="light"
            color="orange"
            size="compact-sm"
            leftSection={<Icon name="alert" size={14} />}
            aria-label={`Проблемы схемы: ${problems.length}`}
          >
            {problems.length}
          </Button>
        </Popover.Target>
        <Popover.Dropdown>
          <Text size="xs" c="dimmed" mb={6}>
            Нажмите на проблему, чтобы перейти к блоку
          </Text>
          {problemsList}
        </Popover.Dropdown>
      </Popover>
    ) : null;

  const onRestoreVersion = (v: AutomationVersionDetail) => {
    editorRef.current?.replaceGraph(v.graph);
    notifications.show({
      color: "blue",
      title: `Версия ${v.version} в черновике`,
      message: "Опубликуйте, чтобы она заработала. Отменить — Ctrl+Z.",
    });
  };

  const paletteContent = readOnly ? (
    <Center p="md">
      <Text size="sm" c="dimmed" ta="center">
        {isViewer
          ? "Вы наблюдатель в этой группе — схему можно только смотреть."
          : "Подключаемся к совместной правке… Схему можно будет менять через пару секунд."}
      </Text>
    </Center>
  ) : blocks.length === 0 ? (
    <Center p="md">
      <Text size="sm" c="dimmed">
        Каталог блоков пуст
      </Text>
    </Center>
  ) : (
    <Palette
      blocks={paletteBlocks}
      hasTrigger={triggers.length > 0}
      triggersFull={triggers.length >= MAX_TRIGGERS}
      empty={!flow.nodes.some((n) => n.type !== "note")}
      onAdd={(b) => {
        editorRef.current?.addBlock(b);
        setMobilePanel(null);
      }}
      onAddNote={() => {
        editorRef.current?.addNote();
        setMobilePanel(null);
      }}
    />
  );

  const rightContent = executionId ? (
    <Stack p="md" gap="sm">
      <Group justify="space-between">
        <Title order={5}>Тестовый запуск</Title>
        <CloseButton aria-label="Скрыть результат" onClick={() => setExecutionId(null)} />
      </Group>
      {execution.isPending ? (
        <Loader />
      ) : execution.isError ? (
        <ErrorState error={execution.error} onRetry={() => execution.refetch()} />
      ) : (
        <>
          <Group gap="xs">
            <StatusBadge status={execution.data.status} />
            <Text size="sm" c="dimmed">
              {isRunning(execution.data.status)
                ? "ждём результат…"
                : execution.data.status === "waiting"
                  ? "схема ждёт сообщение или реакцию…"
                  : formatDuration(execution.data.duration_ms)}
            </Text>
          </Group>
          {execution.data.error && (
            <Alert color="red" p="xs">
              <RunErrorText text={execution.data.error} graph={graph} blocks={blocks} />
            </Alert>
          )}
          <StepsList steps={execution.data.steps} blocks={blocks} graph={graph} />
          <Anchor component={Link} to={`/executions/${execution.data.id}`} size="sm">
            Открыть запуск
          </Anchor>
        </>
      )}
    </Stack>
  ) : (
    <SettingsPanel
      nodes={flow.nodes}
      edges={flow.edges}
      blocks={blockMap}
      nodeErrors={errors.nodes}
      edgeErrors={errors.edges}
      onSettingsChange={onSettingsChange}
      onBlockChange={(id, def, settings) => editorRef.current?.changeBlock(id, def, settings)}
      onTitleChange={(id, title) => editorRef.current?.updateTitle(id, title)}
      runOutputs={runOutputs}
      automationId={automation.id}
      readonly={readOnly}
      onDeleteNode={(id) => editorRef.current?.deleteNode(id)}
      onDeleteEdge={(id) => editorRef.current?.deleteEdge(id)}
      onDuplicateNode={() =>
        reportPaste(editorRef.current?.duplicate() ?? { pasted: 0, skippedTrigger: false })
      }
    />
  );

  const activeSwitch = (
    <Tooltip
      label={
        !automation.latest_version
          ? "Сначала опубликуйте схему"
          : automation.status === "active"
            ? `Включена · работает v${automation.active_version}`
            : "Выключена"
      }
      withArrow
    >
      <span style={{ display: "inline-flex" }}>
        <Switch
          aria-label={automation.status === "active" ? "Выключить" : "Включить"}
          checked={automation.status === "active"}
          onChange={(e) => onToggleActive(e.currentTarget.checked)}
          disabled={setActive.isPending || (!automation.latest_version && automation.status !== "active")}
        />
      </span>
    </Tooltip>
  );

  return (
    <ReactFlowProvider>
      <Stack gap={0} h="calc(100dvh - var(--app-shell-header-height, 56px))">
        <Paper withBorder radius={0} px={isMobile ? "xs" : "md"} py={6}>
          <Group justify="space-between" wrap="nowrap" gap="sm" mih={36}>
            <Group gap="sm" wrap="nowrap" miw={0} style={{ flex: isMobile ? 1 : undefined }}>
              <Anchor component={Link} to="/automations" size="sm" aria-label="К списку">
                ←
              </Anchor>
              <Tooltip label="Изменить название и описание">
                <UnstyledButton onClick={info.open} miw={0} aria-label="Название и описание">
                  <Title order={5} lineClamp={1} style={{ minWidth: 0 }}>
                    {automation.name}
                  </Title>
                </UnstyledButton>
              </Tooltip>
              <AutomationInfoModal automation={automation} opened={infoOpened} onClose={info.close} />
              {!isMobile && !groupId && (
                <SaveIcon
                  state={autosave.state}
                  onRetry={() => autosave.flush()}
                  hint={withHotkey("сохранить сейчас", "mod+S")}
                />
              )}
              {groupId && <PresenceAvatars groupId={groupId} peers={collab.peers} status={collab.status} />}
            </Group>
            {compact ? (
              <Group gap={6} wrap="nowrap">
                {!isMobile && problemsButton}
                {!isMobile && activeSwitch}
                {publishButton}
                <Menu position="bottom-end" shadow="md" width={240}>
                  <Menu.Target>
                    <ActionIcon variant="default" size="lg" aria-label="Действия">
                      ⋯
                    </ActionIcon>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Label>
                      <SaveIndicator state={autosave.state} onRetry={() => autosave.flush()} />
                    </Menu.Label>
                    <Menu.Item disabled={!historyState.canUndo} onClick={undo}>
                      Отменить
                    </Menu.Item>
                    <Menu.Item disabled={!historyState.canRedo} onClick={redo}>
                      Повторить
                    </Menu.Item>
                    <Menu.Item disabled={readOnly} onClick={align}>
                      Выровнять схему
                    </Menu.Item>
                    <Menu.Item
                      leftSection={<Icon name="play" size={16} />}
                      onClick={() => setTestOpened(true)}
                    >
                      Тестовый запуск
                    </Menu.Item>
                    <Menu.Item
                      leftSection={<Icon name="clock" size={16} />}
                      onClick={() => setVersionsOpened(true)}
                    >
                      Версии
                    </Menu.Item>
                    <Menu.Item
                      leftSection={<Icon name="calendar" size={16} />}
                      component={Link}
                      to={`/executions?automation_id=${automation.id}`}
                    >
                      История запусков
                    </Menu.Item>
                    <Menu.Item onClick={info.open}>Название и описание…</Menu.Item>
                    <Menu.Item onClick={downloadMine}>Скачать схему (JSON)</Menu.Item>
                    {!isViewer && <Menu.Item onClick={shareModal.open}>Поделиться шаблоном…</Menu.Item>}
                    {isMobile && automation.latest_version && (
                      <Menu.Item
                        leftSection={
                          <Icon name={automation.status === "active" ? "pause" : "play"} size={16} />
                        }
                        onClick={() => onToggleActive(automation.status !== "active")}
                      >
                        {automation.status === "active" ? "Выключить" : "Включить"}
                      </Menu.Item>
                    )}
                  </Menu.Dropdown>
                </Menu>
              </Group>
            ) : (
              <Group gap={6} wrap="nowrap">
                <Group gap={2} wrap="nowrap">
                  <Tooltip label={withHotkey("Отменить", "mod+Z")} withArrow>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      size="lg"
                      aria-label="Отменить"
                      disabled={!historyState.canUndo}
                      onClick={undo}
                    >
                      ↶
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label={withHotkey("Повторить", "mod+shift+Z", "mod+Y")} withArrow>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      size="lg"
                      aria-label="Повторить"
                      disabled={!historyState.canRedo}
                      onClick={redo}
                    >
                      ↷
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label={withHotkey("Выровнять схему: блоки сверху вниз", "shift+L")} withArrow>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      size="lg"
                      aria-label="Выровнять схему"
                      disabled={readOnly}
                      onClick={align}
                    >
                      <Icon name="tree" size={18} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
                {problems.length > 0 && <Divider orientation="vertical" />}
                {problemsButton}
                <Divider orientation="vertical" />
                <Group gap={2} wrap="nowrap">
                  <Tooltip label={withHotkey("Тестовый запуск", "mod+Enter")} withArrow>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      size="lg"
                      aria-label="Тестовый запуск"
                      onClick={() => setTestOpened(true)}
                    >
                      <Icon name="play" size={18} />
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label={"Версии и откат"} withArrow>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      size="lg"
                      aria-label="Версии"
                      onClick={() => setVersionsOpened(true)}
                    >
                      <Icon name="clock" size={18} />
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label="История запусков" withArrow>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      size="lg"
                      aria-label="История запусков"
                      component={Link}
                      to={`/executions?automation_id=${automation.id}`}
                    >
                      <Icon name="calendar" size={18} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
                <Divider orientation="vertical" />
                {activeSwitch}
                <Indicator disabled={!hasUnpublished} color="orange" size={8} offset={2} label="">
                  {publishButton}
                </Indicator>
                <Menu position="bottom-end" shadow="md" width={240}>
                  <Menu.Target>
                    <ActionIcon variant="subtle" color="gray" size="lg" aria-label="Ещё">
                      ⋯
                    </ActionIcon>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Item onClick={info.open}>Название и описание…</Menu.Item>
                    <Menu.Item onClick={downloadMine}>Скачать схему (JSON)</Menu.Item>
                    {!isViewer && <Menu.Item onClick={shareModal.open}>Поделиться шаблоном…</Menu.Item>}
                  </Menu.Dropdown>
                </Menu>
              </Group>
            )}
          </Group>
        </Paper>

        {(errors.graph.length > 0 || isConflict || triggerError) && (
          <Stack gap={0}>
            {triggerError && (
              <Alert color="orange" radius={0} py="xs" role="status">
                <Text size="sm">Триггер не работает: {triggerError}</Text>
              </Alert>
            )}
            {isConflict && (
              <Alert color="orange" radius={0} py="xs">
                <Group justify="space-between">
                  <Text size="sm">Схема была изменена в другой вкладке. Сохранение остановлено.</Text>
                  <Group gap="xs">
                    <Button size="compact-sm" variant="subtle" color="orange" onClick={downloadMine}>
                      Скачать мою версию (JSON)
                    </Button>
                    <Button size="compact-sm" variant="light" color="orange" onClick={onReload}>
                      Обновить
                    </Button>
                  </Group>
                </Group>
              </Alert>
            )}
            {errors.graph.length > 0 && (
              <Alert
                color="red"
                radius={0}
                py="xs"
                role="alert"
                withCloseButton
                onClose={() => setErrors({ ...errors, graph: [] })}
              >
                {errors.graph.join(" · ")}
              </Alert>
            )}
          </Stack>
        )}

        <Group gap={0} align="stretch" wrap="nowrap" style={{ flex: 1, minHeight: 0 }}>
          {!isMobile && (
            <SidePanel
              side="left"
              width={240}
              title="блоки"
              heading="Блоки"
              collapsed={paletteCollapsed}
              onToggle={() => togglePalette()}
            >
              {paletteContent}
            </SidePanel>
          )}
          <Box style={{ flex: 1, minWidth: 0, position: "relative" }}>
            <FlowEditor
              readOnly={readOnly}
              ref={editorRef}
              initialGraph={initialDraft.graph}
              blocks={blocks}
              nodeErrors={nodeErrorSet}
              edgeErrors={edgeErrorSet}
              runStatus={runStatus}
              nodeMarks={nodeMarks}
              onMissingCredential={onMissingCredential}
              remoteMarks={groupId ? collab.marks : undefined}
              overlay={groupId ? <RemoteCursors peers={collab.peers} /> : undefined}
              onCursor={groupId ? onCursor : undefined}
              onChange={onFlowChange}
              onHistoryChange={setHistory}
            />
            {automation.group_id && automation.my_role !== "owner" ? (
              // В группе подключения добавляет владелец — участник просит его.
              <AskOwnerModal
                groupId={automation.group_id}
                opened={!!credentialFor}
                onClose={() => setCredentialFor(null)}
                type={credentialFor?.type}
              />
            ) : (
              <CredentialWizardModal
                opened={!!credentialFor}
                onClose={() => setCredentialFor(null)}
                type={credentialFor?.type}
                onCreated={onCredentialCreated}
              />
            )}
            {flow.nodes.length === 0 && (
              <Center pos="absolute" inset={0} p="md" style={{ pointerEvents: "none" }}>
                <Text c="dimmed" ta="center">
                  {isMobile
                    ? "Нажмите «Блоки» внизу и добавьте триггер, чтобы начать"
                    : "Перетащите триггер из палитры, чтобы начать"}
                </Text>
              </Center>
            )}
            {!isMobile && !assistantOpened && (
              // Над мини-картой (ТЗ «удобство», п. 6).
              <Button
                pos="absolute"
                right={16}
                bottom={editorSettings.minimap ? 180 : 16}
                radius="xl"
                size="sm"
                style={{ zIndex: 5 }}
                leftSection={<Icon name="sparkle" size={16} />}
                onClick={() => setAssistantOpened(true)}
              >
                Помощь ИИ
              </Button>
            )}
            <AssistantPanel
              automationId={automation.id}
              opened={assistantOpened}
              onClose={() => setAssistantOpened(false)}
              mobile={isMobile}
              blocks={blocks}
              getGraph={() => graph}
              canApply={!readOnly}
              onApply={(g) => editorRef.current?.replaceGraph(layoutGraph(g))}
            />
            {isMobile && (
              <Group pos="absolute" bottom={12} right={12} gap="xs" className="af-mobile-fabs">
                <ActionIcon
                  radius="xl"
                  size="lg"
                  variant="default"
                  aria-label="Помощь ИИ"
                  onClick={() => setAssistantOpened(true)}
                >
                  <Icon name="sparkle" size={18} />
                </ActionIcon>
                {problems.length > 0 && (
                  <Popover position="top-end" withArrow shadow="md">
                    <Popover.Target>
                      <Button
                        color="orange"
                        variant="filled"
                        radius="xl"
                        size="sm"
                        leftSection={<Icon name="alert" size={16} />}
                      >
                        {problems.length}
                      </Button>
                    </Popover.Target>
                    <Popover.Dropdown maw="calc(100vw - 32px)">{problemsList}</Popover.Dropdown>
                  </Popover>
                )}
                <Button
                  radius="xl"
                  size="sm"
                  variant="default"
                  leftSection={<Icon name="plus" size={16} />}
                  onClick={() => setMobilePanel("palette")}
                >
                  Блоки
                </Button>
                {(selectedNodes.length === 1 || executionId) && (
                  <Button radius="xl" size="sm" onClick={() => setMobilePanel("settings")}>
                    {executionId ? "Результат" : "Настроить"}
                  </Button>
                )}
              </Group>
            )}
          </Box>
          {!isMobile && (
            <SidePanel
              side="right"
              width={340}
              title={executionId ? "результат" : "настройки"}
              heading={executionId ? "Результат" : "Настройки"}
              collapsed={settingsCollapsed}
              onToggle={() => toggleSettings()}
            >
              {rightContent}
            </SidePanel>
          )}
        </Group>
      </Stack>

      {isMobile && (
        <>
          <Drawer
            opened={mobilePanel === "palette"}
            onClose={() => setMobilePanel(null)}
            position="bottom"
            size="75%"
            title="Блоки"
            padding={0}
          >
            {paletteContent}
          </Drawer>
          <Drawer
            opened={mobilePanel === "settings"}
            onClose={() => setMobilePanel(null)}
            position="bottom"
            size="85%"
            title={executionId ? "Результат" : "Настройки"}
            padding={0}
          >
            {rightContent}
          </Drawer>
        </>
      )}

      <VersionsDrawer
        opened={versionsOpened}
        onClose={() => setVersionsOpened(false)}
        automationId={automation.id}
        latestVersion={automation.latest_version}
        activeVersion={automation.active_version}
        currentGraph={graph}
        blocks={blocks}
        onRestore={onRestoreVersion}
      />
      {shareOpened && <ShareTemplateModal automationId={automation.id} opened onClose={shareModal.close} />}
      <TestRunModal
        opened={testOpened}
        triggers={triggers}
        loading={testRun.isPending}
        error={testRun.error}
        onClose={() => {
          setTestOpened(false);
          testRun.reset();
        }}
        onRun={onRun}
      />
    </ReactFlowProvider>
  );
}
