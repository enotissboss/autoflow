import type { Edge } from "@xyflow/react";
import type { BlockFlowNode } from "./graphConvert";
import { blockOf, type BlockCatalog } from "./blockCatalog";
import { nodeLabel } from "./selection";
import { blockIcon, fieldName } from "../data-chips/fieldNames";
import { templateValue } from "../data-chips/templateString";

type JsonSchema = {
  type?: string | string[];
  properties?: Record<string, JsonSchema>;
  title?: string;
  required?: string[];
};

/** Пути до листьев output_schema: message.text, message.chat.id … */
export function schemaPaths(schema: JsonSchema | undefined, prefix: string[] = [], depth = 0): string[] {
  if (!schema || depth > 6) return [];
  const props = schema.properties;
  if (props && Object.keys(props).length > 0) {
    return Object.entries(props).flatMap(([k, s]) => schemaPaths(s, [...prefix, k], depth + 1));
  }
  return prefix.length ? [prefix.join(".")] : [];
}

/** Узлы, из которых есть путь в nodeId (все предыдущие по связям). */
export function upstreamNodeIds(nodeId: string, edges: Edge[]): string[] {
  const seen = new Set<string>();
  const order: string[] = [];
  const queue = [nodeId];
  while (queue.length) {
    const cur = queue.shift()!;
    for (const e of edges) {
      if (e.target === cur && !seen.has(e.source) && e.source !== nodeId) {
        seen.add(e.source);
        order.push(e.source);
        queue.push(e.source);
      }
    }
  }
  return order.reverse();
}

/** Узлы, до которых есть путь из nodeId (сам узел первым). */
export function downstreamNodeIds(nodeId: string, edges: Edge[]): string[] {
  const order = [nodeId];
  for (let i = 0; i < order.length; i++) {
    for (const e of edges) if (e.source === order[i] && !order.includes(e.target)) order.push(e.target);
  }
  return order;
}

/**
 * Тип данных для фильтра: file — file_id фото/файла, chat — id чата, message — id сообщения,
 * user — id пользователя. null — обычные данные, подходят любому полю.
 */
export type DataKind = "file" | "chat" | "message" | "user" | null;

export function pathKind(path: string): DataKind {
  if (/(^|\.)file_id$/.test(path)) return "file";
  if (/(^|\.)chat(\.id|_id)$/.test(path)) return "chat";
  if (/(^|\.)message_id$/.test(path)) return "message";
  if (/(^|\.)(from|user)\.id$/.test(path)) return "user";
  return null;
}

/** Какие данные ждёт поле настроек: по имени и заголовку из settings_schema. */
export function settingKind(name: string, schema?: { title?: string }): DataKind {
  const title = schema?.title ?? "";
  if (/file_id/i.test(name) || /file_id/i.test(title) || /(^|_)photo($|_)/.test(name)) return "file";
  if (/(^|_)chat_id$/.test(name)) return "chat";
  if (/(^|_)message_id$/.test(name)) return "message";
  if (/(^|_)user_id$/.test(name)) return "user";
  return null;
}

/** Данные выхода узла для подстановки: группа = блок-источник. */
export type TemplateOption = {
  nodeId: string;
  /** Название блока-источника по-русски («Сообщение в Telegram», «Запрос к ИИ №2»). */
  group: string;
  blockIcon: string;
  path: string;
  /** Название поля по-русски. */
  label: string;
  icon: string;
  kind: DataKind;
  /** Шаблон для подстановки: {{ n1.message.text }}. */
  value: string;
  /** Значение из последнего тестового запуска, если он был. */
  sample?: string;
};

/** Выходы узлов последнего запуска: node_id → output. */
export type RunOutputs = Record<string, Record<string, unknown> | null | undefined>;

/** Значение по пути (как в executor: ключи и индексы списков). */
export function valueAt(data: unknown, path: string): unknown {
  let cur = data;
  for (const p of path.split(".")) {
    if (Array.isArray(cur) && /^\d+$/.test(p)) cur = cur[Number(p)];
    else if (cur && typeof cur === "object") cur = (cur as Record<string, unknown>)[p];
    else return undefined;
  }
  return cur;
}

/** Пример значения для списка: коротко, одной строкой. Пустые значения примером не считаем. */
export function formatSample(value: unknown): string | undefined {
  if (value === undefined || value === null || value === "") return undefined;
  const s = typeof value === "string" ? value : JSON.stringify(value);
  const line = s.replace(/\s+/g, " ").trim();
  return line.length > 40 ? `${line.slice(0, 39)}…` : line;
}

/**
 * Поля, названия которых задаёт сам пользователь в настройках блока: у «ИИ достанет поля»
 * field_1 … field_5 — это «Имя», «Телефон»… из списка полей. null — обычное поле;
 * undefined — такого поля в настройках нет (field_4, а задано три).
 */
function ownFieldLabel(node: BlockFlowNode, path: string): string | null | undefined {
  const m = node.data.blockType === "ai.extract" ? /^field_(\d)$/.exec(path) : null;
  if (!m) return null;
  const fields = Array.isArray(node.data.settings.fields) ? (node.data.settings.fields as unknown[]) : [];
  const label = fields[Number(m[1]) - 1];
  return typeof label === "string" && label.trim() ? label.trim() : undefined;
}

/**
 * Список «Данные из прошлых блоков» для узла: поля output_schema предыдущих узлов. С несколькими
 * триггерами — только узлов, которые выполняются при любом триггере этого узла (как на бэкенде).
 */
export function templateOptions(
  nodeId: string,
  nodes: BlockFlowNode[],
  edges: Edge[],
  blocks: BlockCatalog,
  outputs?: RunOutputs,
): TemplateOption[] {
  const triggersOf = (id: string) =>
    new Set(
      [id, ...upstreamNodeIds(id, edges)].filter((x) => {
        const n = nodes.find((m) => m.id === x);
        return !!n && blockOf(blocks, n.data.blockType, n.data.version)?.category === "trigger";
      }),
    );
  const mine = triggersOf(nodeId);
  const always = (id: string) => {
    const theirs = triggersOf(id);
    return [...mine].every((t) => theirs.has(t));
  };
  return upstreamNodeIds(nodeId, edges)
    .filter(always)
    .flatMap((id) => {
      const node = nodes.find((n) => n.id === id);
      const def = node && blockOf(blocks, node.data.blockType, node.data.version);
      if (!def) return [];
      const group = nodeLabel(id, nodes, blocks);
      const output = outputs?.[id];
      return schemaPaths(def.output_schema as JsonSchema).flatMap((path) => {
        const own = ownFieldLabel(node, path);
        if (own === undefined) return [];
        const name = { ...fieldName(def.type, path, def.output_schema), ...(own ? { label: own } : {}) };
        return {
          nodeId: id,
          group,
          blockIcon: blockIcon(def.type),
          path,
          label: name.label,
          icon: name.icon,
          kind: pathKind(path),
          value: templateValue(id, path),
          sample: output ? formatSample(valueAt(output, path)) : undefined,
        };
      });
    });
}

/** Как показать шаблон {{ nodeId.path }} в поле: иконка, название, блок-источник. */
export type ChipInfo = {
  icon: string;
  label: string;
  /** Название блока-источника; null — такого блока на схеме нет. */
  source: string | null;
  sample?: string;
};

export type DescribeTemplate = (nodeId: string | null, path: string | null, raw: string) => ChipInfo;

export function describeTemplateFor(
  nodes: BlockFlowNode[],
  blocks: BlockCatalog,
  outputs?: RunOutputs,
): DescribeTemplate {
  return (nodeId, path, raw) => {
    const node = nodeId ? nodes.find((n) => n.id === nodeId) : undefined;
    const def = node && blockOf(blocks, node.data.blockType, node.data.version);
    const rawText = raw.replace(/^\{\{\s*|\s*\}\}$/g, "");
    if (!def || !nodeId || !path) return { icon: "⚠️", label: rawText, source: null };
    const name = fieldName(def.type, path, def.output_schema);
    const output = outputs?.[nodeId];
    return {
      icon: name.icon,
      label: ownFieldLabel(node, path) || name.label,
      source: nodeLabel(nodeId, nodes, blocks),
      sample: output ? formatSample(valueAt(output, path)) : undefined,
    };
  };
}

const isEmpty = (v: unknown) => v === undefined || v === null || (typeof v === "string" && v.trim() === "");

/**
 * Автоподстановка при подключении блока: обязательное пустое поле фото/чата получает
 * единственный подходящий вариант из предыдущих блоков. Текстовые поля не трогаем.
 * Возвращает новые настройки или null, если менять нечего.
 */
export function autofillSettings(
  nodeId: string,
  nodes: BlockFlowNode[],
  edges: Edge[],
  blocks: BlockCatalog,
): Record<string, unknown> | null {
  const node = nodes.find((n) => n.id === nodeId);
  const def = node && blockOf(blocks, node.data.blockType, node.data.version);
  if (!node || !def) return null;
  const schema = def.settings_schema as JsonSchema;
  const required = new Set(schema.required ?? []);
  let options: TemplateOption[] | null = null;
  let next: Record<string, unknown> | null = null;
  for (const [name, prop] of Object.entries(schema.properties ?? {})) {
    const kind = settingKind(name, prop);
    // Сами подставляем только фото и чат: сообщение и человека человек выбирает сам.
    if ((kind !== "file" && kind !== "chat") || !required.has(name) || !isEmpty(node.data.settings[name]))
      continue;
    options ??= templateOptions(nodeId, nodes, edges, blocks);
    const fit = options.filter((o) => o.kind === kind);
    if (fit.length !== 1) continue;
    next = { ...(next ?? node.data.settings), [name]: fit[0].value };
  }
  return next;
}

/** Варианты для поля: по типу данных (если не просили «все») и по набранному тексту. */
export function filterOptions(
  options: TemplateOption[],
  kind: DataKind,
  showAll: boolean,
  query: string,
): TemplateOption[] {
  const byKind = kind && !showAll ? options.filter((o) => o.kind === kind) : options;
  const q = query.trim().toLowerCase();
  if (!q) return byKind;
  return byKind.filter((o) => [o.label, o.group, o.path].some((s) => s.toLowerCase().includes(q)));
}
