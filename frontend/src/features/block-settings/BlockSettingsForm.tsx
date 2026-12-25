import Form from "@rjsf/core";
import { Button, Menu } from "@mantine/core";
import type {
  ErrorSchema,
  FieldTemplateProps,
  ObjectFieldTemplateProps,
  RJSFSchema,
  UiSchema,
} from "@rjsf/utils";
import validator from "@rjsf/validator-ajv8";
import { useMemo, useState } from "react";
import type { BlockDefinition } from "../../api/types";
import { credentialFields } from "../credentials/credentialFields";
import type { DescribeTemplate, TemplateOption } from "../flow-editor/templates";
import { settingKind } from "../flow-editor/templates";
import { ChatListField } from "./ChatListField";
import { WeekdaysField } from "./WeekdaysField";
import { QUESTIONS } from "./choiceLabels";
import { localizeErrors } from "./errorText";
import {
  AiModelWidget,
  CredentialWidget,
  ServiceMultiWidget,
  ServiceOptionsWidget,
  TemplateTextWidget,
  type SettingsFormContext,
} from "./widgets";

type Props = {
  block: BlockDefinition;
  settings: Record<string, unknown>;
  onChange: (settings: Record<string, unknown>) => void;
  templates: TemplateOption[];
  describe: DescribeTemplate;
  /** Шаблоны сырой строкой вместо чипов. */
  codeView?: boolean;
  /** Автоматизация: полю чатов — подсказки из её прошлых запусков. */
  automationId?: string;
  extraErrors?: ErrorSchema;
  readonly?: boolean;
};

const widgets = {
  TextWidget: TemplateTextWidget,
  credential: CredentialWidget,
  "ai-model": AiModelWidget,
  "service-options": ServiceOptionsWidget,
  "service-multi": ServiceMultiWidget,
};

/**
 * `x-show-if: {to: "person"}` — поле нужно, только когда другое поле равно значению;
 * список (`{expected: ["video", "voice"]}`) — равно одному из значений.
 */
function hiddenByCondition(prop: unknown, settings: Record<string, unknown>, properties: Record<string, unknown>) {
  const rule = (prop as Record<string, unknown>)["x-show-if"] as Record<string, unknown> | undefined;
  if (!rule) return false;
  return Object.entries(rule).some(([field, wanted]) => {
    const current = settings[field] ?? (properties[field] as { default?: unknown } | undefined)?.default;
    return Array.isArray(wanted) ? !wanted.includes(current) : current !== wanted;
  });
}
const fields = { chatList: ChatListField, hidden: () => null, weekdays: WeekdaysField };

/** Элемент списка объектов (шаг «Действий на сайте»): поля с x-show-if — по значениям этого элемента. */
function ShowIfObjectTemplate(props: ObjectFieldTemplateProps) {
  const Default = props.registry.templates.ObjectFieldTemplate;
  const data = (props.formData ?? {}) as Record<string, unknown>;
  const properties = (props.schema.properties ?? {}) as Record<string, unknown>;
  const shown = props.properties.filter((p) => !hiddenByCondition(properties[p.name], data, properties));
  return <Default {...props} properties={shown} />;
}

/** Подпись кнопки редких полей, если у блока это фильтры, а не «параметры». */
const ADD_LABEL: Record<string, string> = { "jira.search": "+ Добавить фильтр" };

/** Пусто или по умолчанию — редкое поле можно не показывать. */
function isUnset(value: unknown, fallback: unknown) {
  if (value === undefined || value === null || value === "") return true;
  if (Array.isArray(value) && value.length === 0) return true;
  return JSON.stringify(value) === JSON.stringify(fallback);
}

/** Редкое поле, добавленное через «+ Добавить параметр»: обычное поле и крестик «убрать». */
function AdvancedFieldTemplate(props: FieldTemplateProps) {
  const Default = props.registry.templates.FieldTemplate;
  const ctx = props.registry.formContext as SettingsFormContext;
  const name = props.id.replace(/^root_/, "");
  return (
    <div className="aa-advanced-field">
      <Default {...props} />
      {!props.readonly && ctx.removeAdvanced && (
        <button
          type="button"
          className="aa-advanced-field__remove"
          aria-label={`Убрать параметр «${props.label}»`}
          title="Убрать параметр"
          onClick={() => ctx.removeAdvanced?.(name)}
        >
          ×
        </button>
      )}
    </div>
  );
}

/** Список объектов: у его элементов могут быть поля, видимые только при нужном значении другого поля. */
function isObjectList(prop: unknown) {
  const p = prop as { type?: unknown; items?: { type?: unknown } } | undefined;
  return p?.type === "array" && p.items?.type === "object";
}

/** Список ID чатов (chat_ids) — «Откуда слушаем сообщения» вместо сырого массива. */
function isChatList(name: string, prop: unknown) {
  const p = prop as { type?: unknown; items?: { type?: unknown } } | undefined;
  return /(^|_)chat_ids$/.test(name) && p?.type === "array" && p.items?.type === "integer";
}

/** Форма настроек узла по settings_schema блока (@rjsf). */
export function BlockSettingsForm({
  block,
  settings,
  onChange,
  templates,
  describe,
  codeView = false,
  automationId,
  extraErrors,
  readonly,
}: Props) {
  const baseSchema = block.settings_schema as RJSFSchema;
  // Редкие поля (x-advanced), которые пользователь добавил сам; с заполненным значением видны всегда.
  const [opened, setOpened] = useState<Set<string>>(() => new Set());
  const { schema, uiSchema, addable } = useMemo(() => {
    const ui: UiSchema = { "ui:submitButtonOptions": { norender: true } };
    const properties = { ...((baseSchema.properties ?? {}) as Record<string, RJSFSchema>) };
    const addable: { name: string; title: string }[] = [];
    const shownAdvanced: string[] = [];
    for (const [name, prop] of Object.entries(properties)) {
      const raw = prop as Record<string, unknown>;
      if (raw["x-advanced"] && !raw["x-hidden"] && !hiddenByCondition(prop, settings, properties)) {
        if (!opened.has(name) && isUnset(settings[name], prop.default)) {
          addable.push({ name, title: QUESTIONS[block.type]?.[name] ?? prop.title ?? name });
          ui[name] = { "ui:field": "hidden" };
          continue;
        }
        shownAdvanced.push(name);
      }
      const widget = typeof prop === "object" ? (prop as Record<string, unknown>)["x-widget"] : undefined;
      // x-hidden: поле заполняет executor (wait_key у «Вопроса с кнопками») — в форме его нет.
      if ((prop as Record<string, unknown>)["x-hidden"] || hiddenByCondition(prop, settings, properties))
        ui[name] = { "ui:field": "hidden" };
      // Выбор подключения — у каждого поля с x-widget: credential (у «Запрос к ИИ» их два).
      else if (widget === "credential" || name === "credential_id") ui[name] = { "ui:widget": "credential" };
      // Модель OpenRouter (у «Запрос к ИИ»): список с поиском и ценой + любой id вручную.
      else if (widget === "ai-model") ui[name] = { "ui:widget": "ai-model" };
      // Список из сервиса подключения: воронки и стадии CRM, базы Notion, цели Метрики.
      else if ((prop as Record<string, unknown>)["x-options"] && !codeView)
        ui[name] = { "ui:widget": prop.type === "array" ? "service-multi" : "service-options" };
      // Чёрный список (exclude_chat_ids) — режим «Из всех, кроме выбранных» того же поля, отдельно не рисуем.
      else if (isChatList(name, prop) && name.startsWith("exclude_") && name.slice(8) in properties)
        ui[name] = { "ui:field": "hidden" };
      else if (name === "weekdays" && prop.type === "array") ui[name] = { "ui:field": "weekdays" };
      else if (isObjectList(prop)) ui[name] = { items: { "ui:ObjectFieldTemplate": ShowIfObjectTemplate } };
      else if (isChatList(name, prop))
        ui[name] = {
          "ui:field": "chatList",
          "ui:options": { excludeField: `exclude_${name}` in properties ? `exclude_${name}` : undefined },
        };
      // Чат, фото, сообщение, человек: вопрос вместо названия поля, формат ID — только при ручном вводе.
      else if (!codeView && prop.type === "string" && settingKind(name, prop)) {
        ui[name] = {
          "ui:title": QUESTIONS[block.type]?.[name] ?? prop.title,
          "ui:options": { hint: prop.description },
        };
        properties[name] = { ...prop, description: undefined };
      }
    }
    for (const name of shownAdvanced)
      ui[name] = { ...((ui[name] as object | undefined) ?? {}), "ui:FieldTemplate": AdvancedFieldTemplate };
    return { schema: { ...baseSchema, properties }, uiSchema: ui, addable };
  }, [baseSchema, block.type, codeView, settings, opened]);
  const credentialNames = useMemo(() => new Set(credentialFields(block).map((c) => c.field)), [block]);
  const formContext: SettingsFormContext = {
    credentialType: block.credential_type ?? null,
    templates,
    describe,
    codeView,
    formData: settings,
    automationId,
    patchSettings: (patch) => onChange({ ...settings, ...patch }),
    removeAdvanced: (name) => {
      setOpened((prev) => {
        const next = new Set(prev);
        next.delete(name);
        return next;
      });
      const fallback = (baseSchema.properties?.[name] as RJSFSchema | undefined)?.default;
      const next = { ...settings };
      if (fallback === undefined) delete next[name];
      else next[name] = fallback;
      onChange(next);
    },
  };

  return (
    <>
      <Form
        className="aa-rjsf"
        schema={schema}
        uiSchema={uiSchema}
        formData={settings}
        validator={validator}
        widgets={widgets}
        fields={fields}
        formContext={formContext}
        extraErrors={extraErrors}
        // Невыбранное подключение поле показывает подсказкой с кнопкой мастера, а не красной ошибкой.
        transformErrors={(errs) =>
          localizeErrors(
            errs.filter(
              (e) => !(e.name === "required" && credentialNames.has(String(e.params?.missingProperty))),
            ),
          )
        }
        liveValidate
        showErrorList={false}
        noHtml5Validate
        readonly={readonly}
        onChange={(e) => onChange((e.formData ?? {}) as Record<string, unknown>)}
      />
      {!readonly && addable.length > 0 && (
        <Menu position="bottom-start" width="target" withinPortal>
          <Menu.Target>
            <Button variant="light" size="xs" fullWidth className="aa-add-param">
              {ADD_LABEL[block.type] ?? "+ Добавить параметр"}
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            {addable.map((f) => (
              <Menu.Item key={f.name} onClick={() => setOpened((prev) => new Set(prev).add(f.name))}>
                {f.title}
              </Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>
      )}
    </>
  );
}
