import type { RJSFSchema } from "@rjsf/utils";
import validator from "@rjsf/validator-ajv8";
import type { BlockDefinition, Graph } from "../../api/types";
import { blockOf, type BlockCatalog } from "./blockCatalog";

/** Проблема схемы, из-за которой её нельзя опубликовать. */
export type Problem = {
  message: string;
  /** Блок, к которому относится проблема (клик — выделить его). */
  nodeId?: string;
  edgeId?: string;
};

type JsonSchema = { title?: string; format?: string; properties?: Record<string, JsonSchema> };

/** Сколько триггеров может быть в одной схеме (как MAX_TRIGGERS на бэкенде). */
export const MAX_TRIGGERS = 10;

const TEMPLATE_REF = /\{\{\s*(n\d+)\./g;
const hasTemplate = (v: unknown) => typeof v === "string" && v.includes("{{");

const KEYWORD_TEXT: Record<string, string> = {
  minLength: "слишком короткое значение",
  maxLength: "слишком длинное значение",
  minimum: "значение меньше допустимого",
  maximum: "значение больше допустимого",
  minItems: "нужно хотя бы одно значение",
  pattern: "неверный формат",
  format: "неверный формат",
  enum: "недопустимое значение",
  type: "неверный тип значения",
};

/**
 * Проверка черновика на клиенте — те же правила, что у бэкенда при публикации
 * (backend/…/blocks/graph.py): от 1 до MAX_TRIGGERS триггеров, без циклов, всё связано
 * с каким-то триггером, настройки по settings_schema, шаблоны {{ nX.… }} только из предыдущих
 * блоков — и только тех, до которых доходят все триггеры этого блока (иначе данных нет).
 * Поля с шаблонами, как и на бэкенде, проверяются только при запуске.
 */
export function validateGraph(
  graph: Graph,
  blocks: BlockCatalog,
  label: (nodeId: string) => string,
): Problem[] {
  const problems: Problem[] = [];
  const ids = new Set(graph.nodes.map((n) => n.id));
  const isTrigger = (type: string) => blocks.get(type)?.category === "trigger";

  if (graph.nodes.length === 0) return [{ message: "Схема пустая: добавьте триггер из палитры" }];

  for (const node of graph.nodes) {
    if (!blocks.has(node.type))
      problems.push({ nodeId: node.id, message: `Блок «${node.type}» не найден в каталоге — удалите его` });
  }

  const triggers = graph.nodes.filter((n) => isTrigger(n.type));
  if (triggers.length === 0) problems.push({ message: "Нет триггера: схема должна начинаться с триггера" });
  if (triggers.length > MAX_TRIGGERS)
    problems.push({ nodeId: triggers[MAX_TRIGGERS].id, message: `Триггеров не больше ${MAX_TRIGGERS}` });

  const children = new Map(graph.nodes.map((n) => [n.id, new Set<string>()]));
  const parents = new Map(graph.nodes.map((n) => [n.id, new Set<string>()]));
  for (const e of graph.edges) {
    if (!ids.has(e.source) || !ids.has(e.target)) continue;
    children.get(e.source)!.add(e.target);
    parents.get(e.target)!.add(e.source);
    const target = graph.nodes.find((n) => n.id === e.target)!;
    if (isTrigger(target.type))
      problems.push({
        edgeId: e.id,
        nodeId: target.id,
        message: `В триггер «${label(target.id)}» не может входить связь`,
      });
  }

  const cycle = cycleNodes(parents, children);
  if (cycle.size > 0)
    problems.push({
      nodeId: [...cycle][0],
      message: `Схема зациклена: ${[...cycle].map(label).join(" → ")}`,
    });

  // Какие триггеры доводят запуск до каждого блока; недостижимое никогда не выполнится.
  const reachedBy = new Map(graph.nodes.map((n) => [n.id, new Set<string>()]));
  for (const t of triggers) for (const id of [t.id, ...reach(t.id, children)]) reachedBy.get(id)?.add(t.id);
  for (const node of graph.nodes) {
    if (triggers.length === 0 || isTrigger(node.type) || reachedBy.get(node.id)!.size > 0) continue;
    const linked = parents.get(node.id)!.size > 0 || children.get(node.id)!.size > 0;
    problems.push({
      nodeId: node.id,
      message: linked
        ? `«${label(node.id)}» не связан с триггером`
        : `«${label(node.id)}» ни с чем не связан`,
    });
  }

  for (const node of graph.nodes) {
    const def = blockOf(blocks, node.type, node.version);
    if (!def) continue;
    problems.push(...settingsProblems(node.id, node.settings ?? {}, def, label));
    const upstream = reach(node.id, parents);
    for (const value of Object.values(node.settings ?? {})) {
      for (const ref of templateRefs(value)) {
        if (!ids.has(ref))
          problems.push({
            nodeId: node.id,
            message: `«${label(node.id)}»: данные из удалённого блока ${ref}`,
          });
        else if (!upstream.has(ref))
          problems.push({
            nodeId: node.id,
            message: `«${label(node.id)}» берёт данные из «${label(ref)}», который выполняется не раньше`,
          });
        else {
          const other = [...reachedBy.get(node.id)!].filter((t) => !reachedBy.get(ref)!.has(t));
          if (other.length)
            problems.push({
              nodeId: node.id,
              message: `«${label(node.id)}»: данных «${label(ref)}» нет при запуске от ${other.map((t) => `«${label(t)}»`).join(", ")}`,
            });
        }
      }
    }
  }

  // Фото для ИИ скачивает бот или аккаунт самой автоматизации (как на бэкенде, graph.requirement).
  const hasBot = graph.nodes.some((n) => {
    const def = blockOf(blocks, n.type, n.version);
    const telegram = def?.credential_type === "telegram_bot" || def?.credential_type === "telegram";
    return telegram && !!(n.settings ?? {}).credential_id;
  });
  for (const node of graph.nodes) {
    const photo = (node.settings ?? {}).photo_file_id;
    if (!hasBot && typeof photo === "string" && photo.trim())
      problems.push({
        nodeId: node.id,
        message: `«${label(node.id)}»: чтобы отправить фото ИИ, в схеме нужен Telegram-бот или аккаунт — триггер «Сообщение в Telegram» или «Ждать сообщение»`,
      });
  }
  return problems;
}

function settingsProblems(
  nodeId: string,
  settings: Record<string, unknown>,
  def: BlockDefinition,
  label: (nodeId: string) => string,
): Problem[] {
  const schema = def.settings_schema as RJSFSchema & JsonSchema;
  const { errors } = validator.rawValidation(schema, settings);
  const seen = new Set<string>();
  const problems: Problem[] = [];
  for (const err of errors ?? []) {
    const field =
      err.keyword === "required"
        ? String((err.params as { missingProperty?: string }).missingProperty ?? "")
        : (err.instancePath.split("/")[1] ?? "");
    if (!field || seen.has(field) || hasTemplate(settings[field])) continue;
    seen.add(field);
    const prop = schema.properties?.[field];
    const title = prop?.title ?? field;
    const isCredential = !!def.credential_type && field === "credential_id";
    const empty = err.keyword === "required" || settings[field] === "" || settings[field] == null;
    const text = isCredential
      ? `не выбрано подключение «${title}»`
      : empty
        ? `не заполнено поле «${title}»`
        : `поле «${title}»: ${KEYWORD_TEXT[err.keyword] ?? "неверное значение"}`;
    problems.push({ nodeId, message: `«${label(nodeId)}»: ${text}` });
  }
  return problems;
}

function templateRefs(value: unknown): string[] {
  const text = typeof value === "string" ? value : JSON.stringify(value ?? "");
  return [...text.matchAll(TEMPLATE_REF)].map((m) => m[1]);
}

function reach(start: string, links: Map<string, Set<string>>): Set<string> {
  const seen = new Set<string>();
  const stack = [...(links.get(start) ?? [])];
  while (stack.length) {
    const id = stack.pop()!;
    if (seen.has(id)) continue;
    seen.add(id);
    stack.push(...(links.get(id) ?? []));
  }
  return seen;
}

/** Узлы цикла: остаются после многократного удаления узлов без входов (Kahn). */
function cycleNodes(parents: Map<string, Set<string>>, children: Map<string, Set<string>>) {
  const degree = new Map([...parents].map(([id, p]) => [id, p.size]));
  const ready = [...degree].filter(([, d]) => d === 0).map(([id]) => id);
  while (ready.length) {
    const id = ready.pop()!;
    for (const c of children.get(id) ?? []) {
      degree.set(c, degree.get(c)! - 1);
      if (degree.get(c) === 0) ready.push(c);
    }
  }
  return new Set([...degree].filter(([, d]) => d > 0).map(([id]) => id));
}
