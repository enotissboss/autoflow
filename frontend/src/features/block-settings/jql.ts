/**
 * Предпросмотр запроса конструктора «Jira: найти карточки» v2 — та же сборка, что на бэкенде
 * (`backend/.../blocks/jira/jql.py`). Обе стороны проверяются примерами `docs/jql-cases.json`:
 * запрос на сайте = запрос, с которым блок пойдёт в Jira.
 */

type Settings = Record<string, unknown>;

const UNITS = new Set(["h", "d"]);
const ORDERS = new Set(["created DESC", "created ASC", "updated DESC", "priority DESC", "duedate ASC"]);
const FIELD_ID = /^[A-Za-z][A-Za-z0-9_.]{0,59}$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const CUSTOM = /^customfield_(\d+)$/;
const FIXED: Record<string, (f: string) => string> = {
  today: (f) => `${f} >= startOfDay()`,
  yesterday: (f) => `${f} >= startOfDay(-1) AND ${f} < startOfDay()`,
  week: (f) => `${f} >= startOfWeek()`,
  month: (f) => `${f} >= startOfMonth()`,
};
const SIGNS: Record<string, string> = { eq: "=", ne: "!=", contains: "~", gt: ">", lt: "<" };

/** Строка JQL: «…» с экранированными \ и ". */
export const quote = (value: string) => `"${value.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;

const str = (v: unknown) => (v === undefined || v === null ? "" : String(v));
const list = (v: unknown) => (Array.isArray(v) ? v.map(str) : []);

function oneOf(field: string, values: string[]): string {
  const clean = values.map((v) => v.trim()).filter(Boolean);
  if (!clean.length) return "";
  if (clean.length === 1) return `${field} = ${quote(clean[0])}`;
  return `${field} in (${clean.map(quote).join(", ")})`;
}

function period(field: string, s: Settings, prefix: string): string {
  const kind = str(s[prefix] ?? "any");
  if (FIXED[kind]) return FIXED[kind](field);
  if (kind === "last") {
    const unit = UNITS.has(str(s[`${prefix}_unit`])) ? str(s[`${prefix}_unit`]) : "d";
    return `${field} >= -${Math.max(1, Math.trunc(Number(s[`${prefix}_n`])) || 1)}${unit}`;
  }
  if (kind === "range") {
    const start = str(s[`${prefix}_from`]).trim();
    const end = str(s[`${prefix}_to`]).trim();
    for (const v of [start, end])
      if (v && !DATE.test(v)) throw new Error(`Дата «${v.slice(0, 20)}» — не в виде ГГГГ-ММ-ДД`);
    return [start && `${field} >= ${quote(start)}`, end && `${field} <= ${quote(`${end} 23:59`)}`]
      .filter(Boolean)
      .join(" AND ");
  }
  return "";
}

function condition(item: Settings): string {
  const name = str(item.field).trim();
  if (!name) return "";
  if (!FIELD_ID.test(name))
    throw new Error(`«${name.slice(0, 40)}» — не id поля (customfield_10105, duedate…)`);
  const custom = CUSTOM.exec(name);
  const field = custom ? `cf[${custom[1]}]` : name;
  const operator = str(item.operator ?? "eq");
  const value = str(item.value);
  if (operator === "empty") return `${field} is EMPTY`;
  if (operator === "not_empty") return `${field} is not EMPTY`;
  if (operator === "in") return oneOf(field, value.split(","));
  if (!SIGNS[operator]) throw new Error(`Неизвестное условие «${operator}»`);
  return `${field} ${SIGNS[operator]} ${quote(value)}`;
}

/** Запрос конструктора; бросает Error с текстом для пользователя (неверная дата, id поля). */
export function buildJql(s: Settings): string {
  const project = str(s.project).trim();
  const parts = [project ? `project = ${quote(project)}` : ""];
  parts.push(oneOf("status", list(s.statuses)));
  parts.push(period("created", s, "created"));
  parts.push(oneOf("issuetype", list(s.issue_types)));
  const assignee = str(s.assignee ?? "any");
  if (assignee === "me") parts.push("assignee = currentUser()");
  else if (assignee === "none") parts.push("assignee is EMPTY");
  else if (assignee === "login") parts.push(oneOf("assignee", [str(s.assignee_login)]));
  parts.push(oneOf("labels", list(s.labels)));
  parts.push(oneOf("priority", list(s.priorities)));
  parts.push(period("updated", s, "updated"));
  const text = str(s.text).trim();
  if (text) parts.push(`text ~ ${quote(text)}`);
  for (const item of Array.isArray(s.conditions) ? (s.conditions as Settings[]) : [])
    parts.push(condition(item ?? {}));
  const where = parts.filter(Boolean).join(" AND ");
  const order = ORDERS.has(str(s.order)) ? str(s.order) : "created DESC";
  return where ? `${where} ORDER BY ${order}` : `ORDER BY ${order}`;
}

/** Блок с конструктором запроса Jira (v1 — только свой JQL). */
export const isJiraBuilder = (type: string, version: number) => type === "jira.search" && version >= 2;
