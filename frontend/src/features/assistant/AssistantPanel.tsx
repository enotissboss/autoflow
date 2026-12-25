import {
  ActionIcon,
  Alert,
  Anchor,
  Autocomplete,
  Badge,
  Box,
  Button,
  CloseButton,
  Drawer,
  FileButton,
  Group,
  Modal,
  Paper,
  Popover,
  ScrollArea,
  Select,
  Stack,
  Text,
  Textarea,
  Tooltip,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { userMessage } from "../../api/errors";
import { useAiModels } from "../../api/queries/ai";
import { askAssistant, useAssistantHistory, useClearAssistant } from "../../api/queries/assistant";
import { useCredentials } from "../../api/queries/credentials";
import type { AssistantMessage, BlockDefinition, Graph } from "../../api/types";
import { Icon } from "../../components/Icon";
import { shrinkImage } from "../../lib/imageResize";
import { readStorage, writeStorage } from "../../lib/storage";
import { GraphPreview } from "../flow-editor/GraphPreview";
import { blockOf, buildCatalog } from "../flow-editor/blockCatalog";
import { diffGraphs } from "../flow-editor/graphDiff";
import { validateGraph } from "../flow-editor/validateGraph";

const DEFAULT_MODEL = "openai/gpt-4o-mini";
const MODEL_KEY = "af.assistantModel";
const MAX_FILES = 5;
const MAX_BYTES = 10 * 1024 * 1024;
const ACCEPT = "image/png,image/jpeg,image/webp,image/gif,.pdf,.docx,.txt,.csv,.json,.md,.tsv";

type Props = {
  automationId: string;
  opened: boolean;
  onClose: () => void;
  mobile: boolean;
  blocks: BlockDefinition[];
  /** Схема на холсте сейчас. */
  getGraph: () => Graph;
  /** Наблюдатель и «Подключение…» применить не могут. */
  canApply: boolean;
  onApply: (graph: Graph) => void;
};

/**
 * «Помощь ИИ» (ТЗ «удобство», п. 6): чат о схеме. ИИ отвечает пояснением и, если нужно, новой схемой —
 * её можно посмотреть с пометками изменений и применить (в группе изменения увидят все, Ctrl+Z отменяет).
 */
export function AssistantPanel(props: Props) {
  const { automationId, opened, onClose, mobile } = props;
  const history = useAssistantHistory(automationId, opened);
  const clear = useClearAssistant(automationId);
  const keys = useCredentials(opened ? "openrouter" : null, automationId);
  const keyList = opened ? (keys.data ?? []).filter((k) => k.type === "openrouter") : [];
  const [credentialId, setCredentialId] = useState<string | null>(null);
  const [model, setModel] = useState(() => readStorage(MODEL_KEY) || DEFAULT_MODEL);
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<{ question: string; files: string[]; answer: string } | null>(null);
  const abort = useRef<AbortController | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const messages = history.data ?? [];

  useEffect(() => {
    viewport.current?.scrollTo({ top: viewport.current.scrollHeight });
  }, [messages.length, pending?.answer, opened]);
  useEffect(() => () => abort.current?.abort(), []);

  const addFiles = async (picked: File[]) => {
    const next = [...files];
    for (const f of picked) {
      if (next.length >= MAX_FILES) {
        notifications.show({ color: "orange", message: `Не больше ${MAX_FILES} файлов` });
        break;
      }
      const small = await shrinkImage(f);
      if (small.size > MAX_BYTES) {
        notifications.show({ color: "orange", message: `«${f.name}» больше 10 МБ` });
        continue;
      }
      next.push(small);
    }
    setFiles(next);
  };

  const send = async () => {
    const question = text.trim();
    if ((!question && !files.length) || busy) return;
    setBusy(true);
    setPending({ question, files: files.map((f) => f.name), answer: "" });
    const controller = new AbortController();
    abort.current = controller;
    let failed: string | null = null;
    try {
      await askAssistant({
        automationId,
        message: question,
        credentialId,
        model: model.trim() || DEFAULT_MODEL,
        graph: props.getGraph(),
        files,
        signal: controller.signal,
        onEvent: (e) => {
          if (e.type === "delta") setPending((p) => p && { ...p, answer: p.answer + e.text });
          else if (e.type === "error") failed = e.text;
        },
      });
      setText("");
      setFiles([]);
      writeStorage(MODEL_KEY, model.trim() || null);
    } catch (e) {
      failed = userMessage(e);
    }
    if (failed) notifications.show({ color: "red", title: "ИИ не ответил", message: failed });
    // Вопрос и ответ сервер уже сохранил (вопрос — даже если ИИ упал или «Стоп») — перечитываем чат.
    await history.refetch();
    setPending(null);
    setBusy(false);
  };

  const stop = () => abort.current?.abort();

  const header = (
    <Group
      justify="space-between"
      wrap="nowrap"
      px="sm"
      py={8}
      style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}
    >
      <Group gap={6} wrap="nowrap">
        <Icon name="sparkle" size={18} />
        <Text fw={600}>Помощь ИИ</Text>
      </Group>
      <Group gap={4} wrap="nowrap">
        <Popover position="bottom-end" width={300} shadow="md" withinPortal>
          <Popover.Target>
            <Tooltip label="Ключ и модель">
              <ActionIcon variant="subtle" color="gray" aria-label="Ключ и модель">
                <Icon name="sliders" size={16} />
              </ActionIcon>
            </Tooltip>
          </Popover.Target>
          <Popover.Dropdown>
            <Stack gap="xs">
              <Select
                label="Ключ OpenRouter"
                data={keyList.map((k) => ({ value: k.id, label: k.name }))}
                value={credentialId ?? keyList[0]?.id ?? null}
                onChange={setCredentialId}
                placeholder="Нет подключений"
                comboboxProps={{ withinPortal: false }}
              />
              <ModelInput value={model} onChange={setModel} />
              <Text size="xs" c="dimmed">
                Платит этот ключ. Запросы считаются в ваш дневной лимит ИИ.
              </Text>
            </Stack>
          </Popover.Dropdown>
        </Popover>
        <Tooltip label="Очистить чат">
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label="Очистить чат"
            disabled={!messages.length || busy}
            loading={clear.isPending}
            onClick={() => clear.mutate()}
          >
            <Icon name="trash" size={16} />
          </ActionIcon>
        </Tooltip>
        {!mobile && <CloseButton aria-label="Закрыть" onClick={onClose} />}
      </Group>
    </Group>
  );

  const body = (
    <Stack gap={0} h="100%" style={{ minHeight: 0 }}>
      {header}
      <ScrollArea viewportRef={viewport} style={{ flex: 1 }} px="sm" py="xs">
        <Stack gap="sm">
          {keys.isSuccess && keyList.length === 0 && (
            <Alert color="orange" p="xs">
              <Text size="sm">
                Нужен ключ OpenRouter. Добавьте его в{" "}
                <Anchor component={Link} to="/credentials">
                  «Подключениях»
                </Anchor>
                .
              </Text>
            </Alert>
          )}
          {messages.length === 0 && !pending && (
            <Text size="sm" c="dimmed">
              Опишите, что должна делать автоматизация, или спросите, почему схема не работает. Можно
              приложить скриншот, PDF, DOCX или таблицу CSV. ИИ видит схему и названия подключений, но не их
              секреты.
            </Text>
          )}
          {messages.map((m) => (
            <Bubble key={m.id} message={m} {...props} />
          ))}
          {pending && (
            <>
              <UserBubble text={pending.question} files={pending.files} />
              <Box>
                <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
                  {pending.answer || "Думаю…"}
                </Text>
              </Box>
            </>
          )}
        </Stack>
      </ScrollArea>
      <Stack gap={6} p="sm" style={{ borderTop: "1px solid var(--mantine-color-default-border)" }}>
        {files.length > 0 && (
          <Group gap={4}>
            {files.map((f, i) => (
              <Badge
                key={`${f.name}-${i}`}
                variant="light"
                rightSection={
                  <CloseButton
                    size="xs"
                    aria-label={`Убрать ${f.name}`}
                    onClick={() => setFiles(files.filter((_, j) => j !== i))}
                  />
                }
              >
                {f.name}
              </Badge>
            ))}
          </Group>
        )}
        <Group gap={6} align="flex-end" wrap="nowrap">
          <FileButton onChange={(f) => void addFiles(f)} accept={ACCEPT} multiple>
            {(p) => (
              <Tooltip label="Приложить файл">
                <ActionIcon {...p} variant="default" size="lg" aria-label="Приложить файл" disabled={busy}>
                  <Icon name="plus" size={16} />
                </ActionIcon>
              </Tooltip>
            )}
          </FileButton>
          <Textarea
            style={{ flex: 1 }}
            autosize
            minRows={1}
            maxRows={6}
            placeholder="Например: присылай в чат новые строки таблицы"
            value={text}
            onChange={(e) => setText(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !mobile) {
                e.preventDefault();
                void send();
              }
            }}
            onPaste={(e) => {
              const pasted = [...e.clipboardData.files];
              if (pasted.length) {
                e.preventDefault();
                void addFiles(pasted);
              }
            }}
            disabled={busy}
            aria-label="Вопрос ИИ"
          />
          {busy ? (
            <Button variant="default" onClick={stop}>
              Стоп
            </Button>
          ) : (
            <ActionIcon
              size="lg"
              aria-label="Отправить"
              onClick={() => void send()}
              disabled={!text.trim() && !files.length}
            >
              <Icon name="send" size={16} />
            </ActionIcon>
          )}
        </Group>
      </Stack>
    </Stack>
  );

  if (mobile)
    return (
      <Drawer
        opened={opened}
        onClose={onClose}
        position="bottom"
        size="90%"
        withCloseButton={false}
        padding={0}
        styles={{ body: { height: "100%" }, content: { display: "flex", flexDirection: "column" } }}
      >
        {body}
      </Drawer>
    );
  if (!opened) return null;
  return (
    <Paper
      shadow="lg"
      withBorder
      radius="md"
      pos="absolute"
      right={12}
      bottom={12}
      w={400}
      h="min(640px, calc(100% - 24px))"
      style={{ zIndex: 20, overflow: "hidden", display: "flex", flexDirection: "column" }}
      className="af-assistant"
    >
      {body}
    </Paper>
  );
}

function ModelInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const models = useAiModels();
  const data = useMemo(() => (models.data ?? []).map((m) => m.id), [models.data]);
  return (
    <Autocomplete
      label="Модель"
      data={data}
      value={value}
      onChange={onChange}
      limit={50}
      placeholder={DEFAULT_MODEL}
      comboboxProps={{ withinPortal: false }}
    />
  );
}

function UserBubble({ text, files }: { text: string; files: string[] }) {
  return (
    <Paper
      p="xs"
      radius="md"
      bg="var(--mantine-color-default-hover)"
      ml="xl"
      style={{ alignSelf: "flex-end" }}
    >
      {text && (
        <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
          {text}
        </Text>
      )}
      {files.length > 0 && (
        <Text size="xs" c="dimmed">
          📎 {files.join(", ")}
        </Text>
      )}
    </Paper>
  );
}

function Bubble({ message, ...props }: Props & { message: AssistantMessage }) {
  if (message.role === "user") return <UserBubble text={message.content} files={message.attachments} />;
  return (
    <Stack gap={6}>
      <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
        {message.content}
      </Text>
      {message.graph && <Proposal graph={message.graph as unknown as Graph} {...props} />}
    </Stack>
  );
}

/** Карточка предложенной схемы: что изменится, посмотреть, применить. */
function Proposal({ graph, blocks, getGraph, canApply, onApply }: Props & { graph: Graph }) {
  const [preview, setPreview] = useState(false);
  const diff = useMemo(() => diffGraphs(graph, getGraph()), [graph, getGraph, preview]); // eslint-disable-line react-hooks/exhaustive-deps
  const summary = diff.same
    ? "Совпадает с текущей схемой"
    : [
        diff.onlyInVersion > 0 && `добавит блоков: ${diff.onlyInVersion}`,
        diff.changed > 0 && `изменит: ${diff.changed}`,
        diff.onlyInCurrent > 0 && `уберёт: ${diff.onlyInCurrent}`,
        diff.edgesChanged && "другие связи",
      ]
        .filter(Boolean)
        .join(" · ");
  // Что в схеме ещё не так (те же правила, что при публикации); подключения человек выберет сам.
  const problems = useMemo(() => {
    const catalog = buildCatalog(blocks);
    const label = (id: string) => {
      const n = graph.nodes.find((x) => x.id === id);
      return n?.title || (n && blockOf(catalog, n.type, n.version)?.title) || id;
    };
    return [...new Set(validateGraph(graph, catalog, label).map((p) => p.message))]
      .filter((m) => !m.includes("не выбрано подключение"))
      .slice(0, 5);
  }, [graph, blocks]);
  const apply = () => {
    onApply(graph);
    setPreview(false);
    notifications.show({ message: "Схема от ИИ на холсте. Отменить — Ctrl+Z." });
  };
  const applyButton = (
    <Button size="xs" onClick={apply} disabled={!canApply || diff.same}>
      Применить
    </Button>
  );
  return (
    <Paper withBorder p="xs" radius="md">
      <Stack gap={6}>
        <Group gap={6}>
          <Icon name="flow" size={16} />
          <Text size="sm" fw={500}>
            Предложенная схема
          </Text>
        </Group>
        <Text size="xs" c="dimmed">
          {summary}
        </Text>
        {problems.length > 0 && (
          <Stack gap={2}>
            <Text size="xs" c="orange" fw={500}>
              После применения поправьте:
            </Text>
            {problems.map((p) => (
              <Text key={p} size="xs" c="orange">
                • {p}
              </Text>
            ))}
          </Stack>
        )}
        <Group gap="xs">
          <Button size="xs" variant="default" onClick={() => setPreview(true)}>
            Показать на схеме
          </Button>
          {canApply ? (
            applyButton
          ) : (
            <Tooltip label="Наблюдатель не может менять схему">
              <span>{applyButton}</span>
            </Tooltip>
          )}
        </Group>
      </Stack>
      <Modal opened={preview} onClose={() => setPreview(false)} title="Схема от ИИ" size="xl">
        <Stack gap="sm">
          <Group gap="md">
            <Group gap={6}>
              <span className="aa-legend aa-legend--changed" /> <Text size="xs">изменён</Text>
            </Group>
            <Group gap={6}>
              <span className="aa-legend aa-legend--added" /> <Text size="xs">новый</Text>
            </Group>
            <Text size="xs" c="dimmed">
              {summary}
            </Text>
          </Group>
          <GraphPreview graph={graph} blocks={blocks} marks={diff.versionMarks} height="60vh" />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPreview(false)}>
              Закрыть
            </Button>
            {applyButton}
          </Group>
        </Stack>
      </Modal>
    </Paper>
  );
}
