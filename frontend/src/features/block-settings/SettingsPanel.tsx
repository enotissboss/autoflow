import {
  ActionIcon,
  Alert,
  Button,
  Divider,
  Group,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import type { Edge } from "@xyflow/react";
import { useMemo } from "react";
import type { BlockDefinition, FieldError } from "../../api/types";
import { confirmAction } from "../../components/ConfirmDialog";
import { HotkeyList } from "../../components/HotkeyList";
import { withHotkey } from "../../lib/hotkeys";
import { useEditorSettings } from "../flow-editor/editorSettings";
import { blockDocsPath } from "../../site/blockDocs";
import { DELETE_BLOCK_SKIP_KEY } from "../../components/skipConfirm";
import type { BlockFlowNode } from "../flow-editor/graphConvert";
import { MULTI_CONDITION, addConditionSettings } from "../flow-editor/families";
import { nodeLabel } from "../flow-editor/selection";
import { describeTemplateFor, templateOptions, type RunOutputs } from "../flow-editor/templates";
import { ActionPicker } from "./ActionPicker";
import { BlockSettingsForm } from "./BlockSettingsForm";
import { JqlPreview } from "./JqlPreview";
import { isJiraBuilder } from "./jql";
import { SheetAccessCheck } from "./SheetAccessCheck";
import { nodeErrorsToSchema } from "./errorSchema";
import { blockOf, portsOf, type BlockCatalog } from "../flow-editor/blockCatalog";

type Props = {
  nodes: BlockFlowNode[];
  edges: Edge[];
  blocks: BlockCatalog;
  nodeErrors: Record<string, FieldError[]>;
  edgeErrors: Record<string, string[]>;
  onSettingsChange: (nodeId: string, settings: Record<string, unknown>) => void;
  /** «Что сделать» блока-семейства: другой блок того же семейства. */
  onBlockChange?: (nodeId: string, def: BlockDefinition, settings?: Record<string, unknown>) => void;
  onDeleteNode: (nodeId: string) => void;
  onDeleteEdge: (edgeId: string) => void;
  onDuplicateNode: () => void;
  onTitleChange: (nodeId: string, title: string) => void;
  /** Выходы узлов последнего тестового запуска: примеры значений в списке данных. */
  runOutputs?: RunOutputs;
  /** Автоматизация: полю чатов — подсказки из её прошлых запусков. */
  automationId?: string;
  /** Наблюдатель группы: настройки видны, но не меняются. */
  readonly?: boolean;
};

/** Правая панель: настройки выбранного узла или выбранной связи. */
/** У блока есть такая настройка (по settings_schema). */
function hasField(def: BlockDefinition, name: string) {
  const props = (def.settings_schema as { properties?: Record<string, unknown> }).properties;
  return !!props && name in props;
}

export function SettingsPanel({
  nodes,
  edges,
  blocks,
  nodeErrors,
  edgeErrors,
  onSettingsChange,
  onBlockChange,
  onDeleteNode,
  onDeleteEdge,
  onDuplicateNode,
  onTitleChange,
  runOutputs,
  automationId,
  readonly = false,
}: Props) {
  const { hotkeyHints, templatesAsCode } = useEditorSettings();
  // Заметка правится прямо на холсте — у неё нет панели настроек.
  const selectedNodes = nodes.filter((n) => n.selected && n.type !== "note");
  const node = selectedNodes.length === 1 ? selectedNodes[0] : null;
  const edge = !node
    ? edges.filter((e) => e.selected).length === 1
      ? edges.find((e) => e.selected)!
      : null
    : null;
  const def = node ? blockOf(blocks, node.data.blockType, node.data.version) : undefined;
  // Список и подписи чипов зависят только от структуры схемы, а не от позиций узлов.
  const structure = JSON.stringify([
    edges.map((e) => [e.source, e.target]),
    nodes.map((n) => [n.id, n.data.blockType, n.data.version]),
  ]);
  const templates = useMemo(
    () => (node ? templateOptions(node.id, nodes, edges, blocks, runOutputs) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [node?.id, structure, blocks, runOutputs],
  );
  const describe = useMemo(
    () => describeTemplateFor(nodes, blocks, runOutputs),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [structure, blocks, runOutputs],
  );
  const errors = useMemo(
    () => nodeErrorsToSchema(node ? nodeErrors[node.id] : undefined),
    [node, nodeErrors],
  );

  const label = (id: string) => nodeLabel(id, nodes, blocks);
  // «+ Добавить ещё условие»: одно условие становится «Несколькими условиями» с этой проверкой.
  const multi = blocks.get(MULTI_CONDITION);
  const moreConditions = node && multi ? addConditionSettings(node.data.blockType, node.data.settings) : null;

  if (edge) {
    const sourceNode = nodes.find((n) => n.id === edge.source);
    const sourceDef = sourceNode && blockOf(blocks, sourceNode.data.blockType, sourceNode.data.version);
    const ports = sourceNode && sourceDef ? portsOf(sourceDef, sourceNode.data.settings) : undefined;
    const port = ports && ports.length > 1 ? ports.find((p) => p.id === edge.sourceHandle)?.title : undefined;
    return (
      <Stack p="md" gap="sm">
        <Title order={5}>Связь</Title>
        <Text size="sm">
          «{label(edge.source)}»{port ? ` (выход «${port}»)` : ""} → «{label(edge.target)}»
        </Text>
        {edgeErrors[edge.id]?.map((m) => (
          <Alert key={m} color="red" p="xs">
            {m}
          </Alert>
        ))}
        {!readonly && (
          <Tooltip label={withHotkey("Удалить связь", "Delete")}>
            <Button color="red" variant="light" onClick={() => onDeleteEdge(edge.id)}>
              Удалить связь
            </Button>
          </Tooltip>
        )}
      </Stack>
    );
  }

  if (!node) {
    return (
      <Stack p="md" gap="xs">
        <Title order={5}>Настройки</Title>
        <Text size="sm" c="dimmed">
          Выберите блок на схеме, чтобы настроить его. Блоки добавляются из палитры слева: перетащите или
          нажмите.
        </Text>
        <Text size="sm" c="dimmed">
          Чтобы соединить блоки, протяните линию от нижней точки одного блока к верхней точке другого.
        </Text>
        {hotkeyHints && (
          <>
            <Divider my={4} />
            <Text size="xs" fw={700} c="dimmed" tt="uppercase">
              Горячие клавиши
            </Text>
            <HotkeyList />
          </>
        )}
      </Stack>
    );
  }

  const remove = async () => {
    const ok = await confirmAction({
      title: `Удалить блок «${label(node.id)}»?`,
      message: "Связи с этим блоком тоже удалятся.",
      confirmLabel: "Удалить",
      skipKey: DELETE_BLOCK_SKIP_KEY,
    });
    if (ok) onDeleteNode(node.id);
  };

  return (
    <Stack p="md" gap="sm">
      <div>
        <Group gap={6} wrap="nowrap" justify="space-between">
          <Title order={5}>{label(node.id)}</Title>
          {def && (
            <Tooltip label="Справка по блоку">
              <ActionIcon
                component="a"
                href={blockDocsPath(def)}
                target="_blank"
                rel="noopener"
                variant="subtle"
                color="gray"
                size="sm"
                aria-label="Справка по блоку"
              >
                ?
              </ActionIcon>
            </Tooltip>
          )}
        </Group>
        {templatesAsCode && (
          <Text size="xs" c="dimmed">
            Код блока для подстановки данных: {node.id}
          </Text>
        )}
        {def && (
          <Text size="sm" c="dimmed">
            {def.description}
          </Text>
        )}
      </div>
      <TextInput
        label="Название блока"
        description="Как блок называется на схеме, в истории запусков и в ошибках"
        placeholder={def?.title ?? node.data.blockType}
        value={node.data.title ?? ""}
        maxLength={100}
        readOnly={readonly}
        onChange={(e) => onTitleChange(node.id, e.currentTarget.value)}
      />
      {errors.general.map((m) => (
        <Alert key={m} color="red" p="xs">
          {m}
        </Alert>
      ))}
      <Divider />
      {def && onBlockChange && (
        <ActionPicker
          type={def.type}
          blocks={blocks}
          readonly={readonly}
          onChange={(d) => onBlockChange(node.id, d)}
        />
      )}
      {def ? (
        <BlockSettingsForm
          // Другое действие — другая форма: раскрытые редкие поля не переносятся.
          key={`${node.id}:${def.type}`}
          block={def}
          settings={node.data.settings}
          onChange={(s) => onSettingsChange(node.id, s)}
          templates={templates}
          describe={describe}
          codeView={templatesAsCode}
          automationId={automationId}
          extraErrors={errors.schema}
          readonly={readonly}
        />
      ) : null}
      {def && isJiraBuilder(def.type, def.version) && node.data.settings.mode !== "jql" && (
        <JqlPreview
          settings={node.data.settings}
          readonly={readonly}
          onEdit={(s) => onSettingsChange(node.id, s)}
        />
      )}
      {moreConditions && multi && onBlockChange && !readonly && (
        <Button
          variant="light"
          size="xs"
          className="aa-add-param"
          onClick={() => onBlockChange(node.id, multi, moreConditions)}
        >
          + Добавить ещё условие
        </Button>
      )}
      {def && def.credential_type === "google_service_account" && hasField(def, "spreadsheet") && (
        <SheetAccessCheck
          credentialId={node.data.settings.credential_id}
          spreadsheet={node.data.settings.spreadsheet}
        />
      )}
      {def ? null : (
        <Alert color="yellow">
          Блок «{node.data.blockType}» не найден в каталоге. Его можно только удалить.
        </Alert>
      )}
      {!readonly && <Divider />}
      <Group grow gap="xs" display={readonly ? "none" : undefined}>
        <Tooltip label={withHotkey("Копия блока с настройками", "mod+D")}>
          <Button variant="default" onClick={onDuplicateNode}>
            Дублировать
          </Button>
        </Tooltip>
        <Tooltip label={withHotkey("Удалить блок", "Delete")}>
          <Button color="red" variant="light" onClick={remove}>
            Удалить блок
          </Button>
        </Tooltip>
      </Group>
    </Stack>
  );
}
