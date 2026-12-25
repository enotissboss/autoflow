import type { BlockDefinition } from "../../api/types";

type Prop = { "x-widget"?: unknown; "x-credential-type"?: unknown };

/** Поля выбора подключения в настройках блока и тип подключения каждого. */
export function credentialFields(def: BlockDefinition): { field: string; type: string; required: boolean }[] {
  const schema = def.settings_schema as { properties?: Record<string, Prop>; required?: string[] };
  const required = new Set(schema.required ?? []);
  return Object.entries(schema.properties ?? {}).flatMap(([field, prop]) => {
    if (prop?.["x-widget"] !== "credential" && field !== "credential_id") return [];
    const type =
      typeof prop?.["x-credential-type"] === "string" ? prop["x-credential-type"] : def.credential_type;
    return type ? [{ field, type, required: required.has(field) }] : [];
  });
}

/** Обязательные подключения, которые в блоке ещё не выбраны. */
export function missingCredentials(
  def: BlockDefinition,
  settings: Record<string, unknown>,
): { field: string; type: string }[] {
  return credentialFields(def)
    .filter((c) => c.required && !settings[c.field])
    .map(({ field, type }) => ({ field, type }));
}
