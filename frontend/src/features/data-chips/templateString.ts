/**
 * Строка настройки ↔ куски «текст / чип». Хранение не меняется: в settings лежит строка
 * с {{ n1.message.text }}, чипы — только отображение. Чип хранит исходный текст шаблона
 * как есть, поэтому строка → чипы → строка всегда даёт ту же строку.
 */

export type Segment =
  | { kind: "text"; text: string }
  /** nodeId/path — null, если внутри {{ }} не путь (такой шаблон показываем сырым). */
  | { kind: "chip"; raw: string; nodeId: string | null; path: string | null };

/** Любой {{ … }} без вложенных скобок — чип. */
const ANY_TEMPLATE = /\{\{([^{}]*)\}\}/g;
/** Путь, который понимает executor (blocks/templates.py): id узла и ключи через точку. */
const REF = /^\s*([A-Za-z0-9_-]+)((?:\.[A-Za-z0-9_-]+)*)\s*$/;

export const templateValue = (nodeId: string, path: string) => `{{ ${nodeId}.${path} }}`;

export function parseTemplate(value: string): Segment[] {
  const out: Segment[] = [];
  let last = 0;
  for (const m of value.matchAll(ANY_TEMPLATE)) {
    const start = m.index ?? 0;
    if (start > last) out.push({ kind: "text", text: value.slice(last, start) });
    const ref = REF.exec(m[1]);
    out.push({
      kind: "chip",
      raw: m[0],
      nodeId: ref ? ref[1] : null,
      path: ref ? ref[2].slice(1) || null : null,
    });
    last = start + m[0].length;
  }
  if (last < value.length) out.push({ kind: "text", text: value.slice(last) });
  return out;
}

export function serializeSegments(segments: Segment[]): string {
  return segments.map((s) => (s.kind === "text" ? s.text : s.raw)).join("");
}

export const hasTemplate = (value: string) => /\{\{[^{}]*\}\}/.test(value);

// ── DOM поля ввода (contentEditable) ──

export const NBSP = String.fromCharCode(0xa0);
export const ZWSP = String.fromCharCode(0x200b);

/** Атрибут чипа с исходным текстом шаблона. */
export const CHIP_ATTR = "data-template";

/**
 * Строка из содержимого поля: текст как есть, чип — его шаблон, <br> и блоки — перенос строки.
 * Неразрывные пробелы, которые браузер ставит в contentEditable, — обычные пробелы.
 */
export function serializeDom(root: Node): string {
  let out = "";
  const walk = (node: Node, isRoot: boolean) => {
    node.childNodes.forEach((child, i) => {
      if (child.nodeType === Node.TEXT_NODE) {
        out += (child.textContent ?? "").replaceAll(NBSP, " ").replaceAll(ZWSP, "");
        return;
      }
      if (!(child instanceof HTMLElement)) return;
      const tpl = child.getAttribute(CHIP_ATTR);
      if (tpl !== null) {
        out += tpl;
        return;
      }
      if (child.tagName === "BR") {
        // Последний <br> в поле браузер добавляет сам, чтобы курсор было куда поставить.
        if (!(isRoot && i === node.childNodes.length - 1)) out += "\n";
        return;
      }
      const block = child.tagName === "DIV" || child.tagName === "P";
      if (block && out !== "" && !out.endsWith("\n")) out += "\n";
      walk(child, false);
    });
  };
  walk(root, true);
  return out;
}
