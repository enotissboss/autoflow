import type { ErrorSchema } from "@rjsf/utils";
import type { FieldError } from "../../api/types";

/**
 * details с loc ["nodes", id, "settings", ...path] → ErrorSchema для @rjsf (extraErrors).
 * Ошибки, которые не относятся к конкретному полю настроек, возвращаются в general.
 */
export function nodeErrorsToSchema(errors: FieldError[] | undefined): {
  schema: ErrorSchema;
  general: string[];
} {
  const schema: Record<string, unknown> = {};
  const general: string[] = [];
  for (const e of errors ?? []) {
    const [, , section, ...path] = e.loc;
    if (section !== "settings" || path.length === 0) {
      general.push(e.msg);
      continue;
    }
    let cur = schema;
    for (const key of path.map(String)) {
      cur[key] ??= {};
      cur = cur[key] as Record<string, unknown>;
    }
    const list = (cur.__errors as string[] | undefined) ?? [];
    cur.__errors = [...list, e.msg];
  }
  return { schema: schema as ErrorSchema, general };
}
