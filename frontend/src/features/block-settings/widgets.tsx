import {
  Alert,
  Autocomplete,
  Button,
  Group,
  MultiSelect,
  Popover,
  Select,
  Stack,
  TagsInput,
  Text,
  TextInput,
  type ComboboxItem,
  type OptionsFilter,
} from "@mantine/core";
import { useMemo, useState } from "react";
import type { WidgetProps } from "@rjsf/utils";
import { CredentialWizardModal } from "../credentials/CredentialWizardModal";
import { credentialLabel, fieldHint } from "../credentials/guides";
import { useAiModels } from "../../api/queries/ai";
import { useCredentialOptions, useCredentials } from "../../api/queries/credentials";
import type { AiModel } from "../../api/types";
import { ChipInput } from "../data-chips/ChipInput";
import { DataChoice } from "./DataChoice";
import { DataList } from "../data-chips/DataList";
import {
  filterOptions,
  settingKind,
  type DescribeTemplate,
  type TemplateOption,
} from "../flow-editor/templates";

export type SettingsFormContext = {
  credentialType: string | null;
  templates: TemplateOption[];
  /** Подпись чипа для шаблона {{ n1.… }}. */
  describe: DescribeTemplate;
  /** «Показать как код»: шаблоны сырой строкой вместо чипов. */
  codeView: boolean;
  /** Текущие настройки узла: виджету модели нужно поле фото. */
  formData: Record<string, unknown>;
  /** Автоматизация (в редакторе): полю чатов — подсказки из её прошлых запусков. */
  automationId?: string;
  /** Поменять сразу несколько настроек (полю чатов: chat_ids и exclude_chat_ids вместе). */
  patchSettings?: (patch: Record<string, unknown>) => void;
  /** Убрать редкое поле (x-advanced) обратно за «+ Добавить параметр». */
  removeAdvanced?: (name: string) => void;
};

/**
 * Выбор подключения: GET /credentials?type=… + ссылка «Добавить подключение».
 * Тип — `x-credential-type` поля (у блока с подключениями двух типов), иначе `credential_type` блока.
 */
export function CredentialWidget(props: WidgetProps) {
  const ctx = props.formContext as SettingsFormContext;
  const fieldType = (props.schema as Record<string, unknown>)["x-credential-type"];
  const credentialType = typeof fieldType === "string" ? fieldType : ctx.credentialType;
  // По автоматизации: админ в чужой схеме выбирает подключения её владельца, а не свои.
  const creds = useCredentials(credentialType, ctx.automationId);
  const data = (creds.data ?? []).map((c) => ({ value: c.id, label: credentialLabel(c, credentialType) }));
  const [wizard, setWizard] = useState(false);
  const guide = fieldHint(credentialType);
  const disabled = props.disabled || props.readonly;
  // Сохранённое значение может ссылаться на удалённое подключение — показываем его как есть.
  if (props.value && !data.some((d) => d.value === props.value))
    data.push({ value: props.value, label: `Неизвестное подключение` });
  // Обязательное подключение не выбрано: вместо красной ошибки — подсказка и кнопка мастера.
  const missing = props.required && !props.value && !creds.isPending;
  return (
    <Stack gap={4}>
      <Select
        id={props.id}
        data={data}
        value={props.value ?? null}
        onChange={(v) => props.onChange(v ?? undefined)}
        placeholder={creds.isPending ? "Загрузка…" : data.length ? "Выберите подключение" : "Подключений нет"}
        disabled={disabled}
        error={props.rawErrors?.length ? true : undefined}
        clearable={!props.required}
        comboboxProps={{ withinPortal: true }}
        aria-label={props.label}
      />
      {missing && (
        <Text size="xs" c="yellow.7">
          ⚠ {guide?.missing ?? "Не выбрано подключение"}
          {data.length ? " — выберите в списке или добавьте новое" : ""}
        </Text>
      )}
      <Button
        variant={missing && !data.length ? "light" : "subtle"}
        size="compact-xs"
        w="fit-content"
        disabled={disabled}
        onClick={() => setWizard(true)}
      >
        {missing && !data.length && guide ? guide.connect : "+ Добавить подключение"}
      </Button>
      <CredentialWizardModal
        opened={wizard}
        onClose={() => setWizard(false)}
        type={credentialType}
        onCreated={(c) => props.onChange(c.id)}
      />
    </Stack>
  );
}

/**
 * Строковое поле с данными предыдущих узлов: шаблоны {{ n1.… }} показаны чипами.
 * В режиме «Показать как код» — обычное поле с сырой строкой, данные дописываются в конец.
 */
export function TemplateTextWidget(props: WidgetProps) {
  const { BaseInputTemplate } = props.registry.templates;
  const ctx = props.formContext as SettingsFormContext;
  const isString = props.schema.type === "string" && !props.schema.format;
  // Поле элемента списка (values-0) берёт тип по имени списка.
  const kind = settingKind((props.name ?? "").replace(/[-_]\d+$/, ""), props.schema);
  const [opened, setOpened] = useState(false);
  const [showAll, setShowAll] = useState(false);
  if (!isString) return <BaseInputTemplate {...props} />;
  const disabled = props.disabled || props.readonly;
  const change = (v: string) => props.onChange(v === "" ? props.options.emptyValue : v);

  if (!ctx.codeView) {
    const examples = props.schema.examples;
    const example = Array.isArray(examples) && typeof examples[0] === "string" ? examples[0] : "";
    const input = {
      id: props.id,
      value: typeof props.value === "string" ? props.value : props.value == null ? "" : String(props.value),
      onChange: change,
      onBlur: () => props.onBlur(props.id, props.value),
      onFocus: () => props.onFocus(props.id, props.value),
      options: ctx.templates,
      describe: ctx.describe,
      disabled,
      invalid: !!props.rawErrors?.length,
      placeholder: props.placeholder || (example && !example.includes("{{") ? example : ""),
      ariaLabel: props.label,
    };
    // Чат, фото, сообщение, человек — выбор по-русски вместо ID (элементы списков — как раньше).
    if (kind && !/[-_]\d+$/.test(props.name ?? ""))
      return (
        <DataChoice
          {...input}
          kind={kind}
          required={props.required}
          hint={typeof props.options.hint === "string" ? props.options.hint : undefined}
          preselect={kind === "chat"}
        />
      );
    return <ChipInput {...input} kind={kind} />;
  }

  const items = filterOptions(ctx.templates, kind, showAll, "");
  return (
    <Stack gap={4}>
      <BaseInputTemplate {...props} />
      <Popover opened={opened} onChange={setOpened} position="bottom-start" withinPortal shadow="md">
        <Popover.Target>
          <Button
            variant="subtle"
            size="compact-xs"
            w="fit-content"
            disabled={disabled}
            onClick={() => {
              setShowAll(false);
              setOpened((o) => !o);
            }}
          >
            + Данные из прошлых блоков
          </Button>
        </Popover.Target>
        <Popover.Dropdown p={4}>
          <DataList
            options={ctx.templates}
            items={items}
            kind={kind}
            showAll={showAll}
            onShowAll={() => setShowAll(true)}
            query=""
            active={-1}
            onPick={(t) => {
              change(`${props.value ?? ""}${t.value}`);
              setOpened(false);
            }}
          />
        </Popover.Dropdown>
      </Popover>
    </Stack>
  );
}

/** Цена модели за 1M токенов: «$0.15 / $0.60 за 1M», «бесплатно» или «цена меняется». */
function modelPrice(m: Pick<AiModel, "prompt_price" | "completion_price">) {
  if (m.prompt_price === null || m.completion_price === null) return "цена меняется";
  if (m.prompt_price === 0 && m.completion_price === 0) return "бесплатно";
  const usd = (v: number) => `$${v < 0.01 && v > 0 ? v.toFixed(4) : v.toFixed(2)}`;
  return `${usd(m.prompt_price)} / ${usd(m.completion_price)} за 1M`;
}

/**
 * Модель OpenRouter (`x-widget: ai-model`): поиск по GET /ai/models (id и имя) с ценой за 1M токенов
 * запроса/ответа, можно ввести любой id. Если задано фото, а модель не понимает изображения — предупреждение.
 */
export function AiModelWidget(props: WidgetProps) {
  const ctx = props.formContext as SettingsFormContext;
  const models = useAiModels();
  const byId = useMemo(() => new Map((models.data ?? []).map((m) => [m.id, m])), [models.data]);
  const data = useMemo(() => (models.data ?? []).map((m) => ({ value: m.id, label: m.id })), [models.data]);
  const filter: OptionsFilter = ({ options, search }) => {
    const q = search.trim().toLowerCase();
    const items = options as ComboboxItem[];
    if (!q || byId.has(search.trim())) return items;
    return items.filter(
      (o) => o.value.toLowerCase().includes(q) || byId.get(o.value)?.name.toLowerCase().includes(q),
    );
  };
  const value = typeof props.value === "string" ? props.value : "";
  const selected = byId.get(value.trim());
  const photo = String(ctx.formData?.photo_file_id ?? "").trim();

  return (
    <Stack gap={4}>
      <Autocomplete
        id={props.id}
        data={data}
        value={value}
        onChange={(v) => props.onChange(v)}
        filter={filter}
        limit={60}
        maxDropdownHeight={320}
        placeholder={
          models.isPending ? "Загрузка моделей…" : "Найдите модель или введите id: openai/gpt-4o-mini"
        }
        disabled={props.disabled || props.readonly}
        error={props.rawErrors?.length ? true : undefined}
        comboboxProps={{ withinPortal: true }}
        aria-label={props.label}
        renderOption={({ option }) => {
          const m = byId.get(option.value);
          return (
            <Stack gap={0} style={{ minWidth: 0 }}>
              <Group gap={6} wrap="nowrap" justify="space-between">
                <Text size="sm" truncate>
                  {m?.name ?? option.value}
                </Text>
                {m?.image_input && (
                  <Text size="xs" c="dimmed" style={{ flexShrink: 0 }}>
                    фото
                  </Text>
                )}
              </Group>
              <Text size="xs" c="dimmed" truncate>
                {option.value} · {m ? modelPrice(m) : ""}
              </Text>
            </Stack>
          );
        }}
      />
      {selected ? (
        <Text size="xs" c="dimmed">
          {selected.name} · {modelPrice(selected)}
          {selected.image_input ? " · понимает фото" : ""}
        </Text>
      ) : models.isError ? (
        <Text size="xs" c="dimmed">
          Список моделей недоступен — введите id модели вручную (openrouter.ai/models).
        </Text>
      ) : (
        models.data &&
        value.trim() && (
          <Text size="xs" c="orange">
            Такой модели нет в каталоге OpenRouter — проверьте id.
          </Text>
        )
      )}
      {photo && selected && !selected.image_input && (
        <Alert color="yellow" p="xs">
          <Text size="xs">
            Задано фото, а модель «{selected.name}» не понимает изображения — выберите модель с пометкой
            «фото».
          </Text>
        </Alert>
      )}
    </Stack>
  );
}

/**
 * Поле со списком из сервиса подключения (`x-options: {kind, parent}`): воронки и стадии CRM, базы Notion,
 * цели Метрики. Список зависит от выбранного подключения и поля-«родителя» (стадии — от воронки). Нет
 * подключения или сервис не ответил — обычное поле для ID и подсказка, почему списка нет.
 */
export function ServiceOptionsWidget(props: WidgetProps) {
  const ctx = props.formContext as SettingsFormContext;
  const spec = (props.schema as Record<string, unknown>)["x-options"] as { kind: string; parent?: string };
  const credentialId = typeof ctx.formData.credential_id === "string" ? ctx.formData.credential_id : null;
  const parent = spec.parent ? String(ctx.formData[spec.parent] ?? "") : "";
  const options = useCredentialOptions(credentialId, spec.kind, parent);
  const data = (options.data?.options ?? []).map((o) => ({ value: o.value, label: o.label }));
  const value = typeof props.value === "string" ? props.value : props.value == null ? "" : String(props.value);
  if (value && !data.some((d) => d.value === value)) data.push({ value, label: `ID ${value}` });
  const disabled = props.disabled || props.readonly;
  const hint = !credentialId
    ? "Сначала выберите подключение — появится список"
    : options.isPending
      ? null
      : options.data?.error ?? (data.length ? null : "Список пуст");
  if (!credentialId || (!options.isPending && !data.length)) {
    return (
      <Stack gap={4}>
        <TextInput
          id={props.id}
          value={value}
          onChange={(e) => props.onChange(e.currentTarget.value === "" ? props.options.emptyValue : e.currentTarget.value)}
          disabled={disabled}
          placeholder="ID"
          aria-label={props.label}
          error={props.rawErrors?.length ? true : undefined}
        />
        {hint && (
          <Text size="xs" c="dimmed">
            {hint}
          </Text>
        )}
      </Stack>
    );
  }
  return (
    <Select
      id={props.id}
      data={data}
      value={value || null}
      onChange={(v) => props.onChange(v ?? props.options.emptyValue)}
      searchable
      clearable={!props.required}
      disabled={disabled}
      placeholder={options.isPending ? "Загрузка…" : "Выберите"}
      nothingFoundMessage="Ничего не найдено"
      comboboxProps={{ withinPortal: true }}
      aria-label={props.label}
      error={props.rawErrors?.length ? true : undefined}
    />
  );
}

/**
 * Несколько значений из списка сервиса (`x-options` у поля-списка): статусы, типы, приоритеты Jira.
 * Нет подключения или сервис не ответил — значения вписываются вручную (Enter после каждого).
 */
export function ServiceMultiWidget(props: WidgetProps) {
  const ctx = props.formContext as SettingsFormContext;
  const spec = (props.schema as Record<string, unknown>)["x-options"] as { kind: string; parent?: string };
  const credentialId = typeof ctx.formData.credential_id === "string" ? ctx.formData.credential_id : null;
  const parent = spec.parent ? String(ctx.formData[spec.parent] ?? "") : "";
  const options = useCredentialOptions(credentialId, spec.kind, parent);
  const value = Array.isArray(props.value) ? (props.value as unknown[]).map(String) : [];
  const data = (options.data?.options ?? []).map((o) => ({ value: o.value, label: o.label }));
  for (const v of value) if (!data.some((d) => d.value === v)) data.push({ value: v, label: v });
  const disabled = props.disabled || props.readonly;
  const loaded = !!credentialId && !options.isPending && (options.data?.options ?? []).length > 0;
  const hint = !credentialId
    ? "Сначала выберите подключение — появится список"
    : options.isPending
      ? null
      : (options.data?.error ?? (loaded ? null : "Список пуст — впишите значения вручную"));
  const common = {
    id: props.id,
    value,
    onChange: (v: string[]) => props.onChange(v),
    disabled,
    "aria-label": props.label,
    error: props.rawErrors?.length ? true : undefined,
    clearable: true,
  };
  return (
    <Stack gap={4}>
      {loaded ? (
        <MultiSelect
          {...common}
          data={data}
          searchable
          placeholder={value.length ? undefined : "Любой — выберите"}
          nothingFoundMessage="Ничего не найдено"
          comboboxProps={{ withinPortal: true }}
        />
      ) : (
        <TagsInput {...common} placeholder={options.isPending ? "Загрузка…" : "Впишите и нажмите Enter"} />
      )}
      {hint && (
        <Text size="xs" c="dimmed">
          {hint}
        </Text>
      )}
    </Stack>
  );
}
