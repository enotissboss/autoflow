/** DOM поля с чипами (contentEditable): построение содержимого, вставка, курсор. */
import type { DescribeTemplate } from "../flow-editor/templates";
import { CHIP_ATTR, parseTemplate, ZWSP, type Segment } from "./templateString";

export const REMOVE_ATTR = "data-chip-remove";

export function chipElement(
  seg: Extract<Segment, { kind: "chip" }>,
  describe: DescribeTemplate,
  removable: boolean,
) {
  const info = describe(seg.nodeId, seg.path, seg.raw);
  const el = document.createElement("span");
  el.className = info.source ? "aa-chip" : "aa-chip aa-chip--unknown";
  el.setAttribute(CHIP_ATTR, seg.raw);
  el.setAttribute("contenteditable", "false");
  el.title = [
    info.source ? `${info.label} · ${info.source}` : "Неизвестные данные: блока нет на схеме",
    seg.raw,
    info.sample !== undefined ? `Пример: ${info.sample}` : "",
  ]
    .filter(Boolean)
    .join("\n");
  const part = (cls: string, text: string) => {
    const s = document.createElement("span");
    s.className = cls;
    s.textContent = text;
    el.appendChild(s);
    return s;
  };
  part("aa-chip__icon", info.icon);
  part("aa-chip__label", info.label);
  if (info.source) part("aa-chip__source", `· ${info.source}`);
  if (removable) {
    const x = part("aa-chip__remove", "×");
    x.setAttribute(REMOVE_ATTR, "");
    x.setAttribute("aria-label", "Убрать");
  }
  return el;
}

/** Содержимое поля из строки: текст, чипы, переносы строк — <br>. */
export function buildFragment(value: string, describe: DescribeTemplate, removable = true): DocumentFragment {
  const frag = document.createDocumentFragment();
  for (const seg of parseTemplate(value)) {
    if (seg.kind === "chip") {
      frag.appendChild(chipElement(seg, describe, removable));
      continue;
    }
    seg.text.split("\n").forEach((line, i) => {
      if (i > 0) frag.appendChild(document.createElement("br"));
      if (line) frag.appendChild(document.createTextNode(line));
    });
  }
  // Перенос в конце виден, только если за ним есть ещё один <br>.
  if (value.endsWith("\n")) frag.appendChild(document.createElement("br"));
  // Курсору нужно текстовое место рядом с чипом: иначе клик в конце поля ставит его внутрь чипа.
  // Невидимый пробел нулевой ширины в строку не попадает (serializeDom).
  for (const chip of [...frag.childNodes].filter(isChip)) {
    if (!(chip.nextSibling instanceof Text))
      frag.insertBefore(document.createTextNode(ZWSP), chip.nextSibling);
    if (!(chip.previousSibling instanceof Text)) frag.insertBefore(document.createTextNode(ZWSP), chip);
  }
  return frag;
}

const isChip = (n: Node | null | undefined): n is HTMLElement =>
  n instanceof HTMLElement && n.hasAttribute(CHIP_ATTR);

/** Чип, внутри которого стоит курсор (так бывает после клика рядом с ним). */
export function chipAround(root: HTMLElement, node: Node | null): HTMLElement | null {
  const chip = (node instanceof Element ? node : node?.parentElement)?.closest(`[${CHIP_ATTR}]`);
  return chip instanceof HTMLElement && root.contains(chip) ? chip : null;
}

/** Текст из одних невидимых пробелов (или пустой). */
const blank = (s: string) => s.replaceAll(ZWSP, "") === "";

export function fragmentHtml(frag: DocumentFragment) {
  const div = document.createElement("div");
  div.appendChild(frag);
  return div.innerHTML;
}

export function placeCaretAtEnd(el: HTMLElement) {
  const sel = window.getSelection();
  if (!sel) return;
  const r = document.createRange();
  r.selectNodeContents(el);
  r.collapse(false);
  sel.removeAllRanges();
  sel.addRange(r);
}

/**
 * Вставка через execCommand: её отменяет обычный Ctrl+Z поля. Где execCommand не работает
 * (тесты в jsdom), вставляем в выделение напрямую.
 */
export function insertHtml(html: string) {
  let ok = false;
  try {
    ok = document.execCommand("insertHTML", false, html);
  } catch {
    ok = false;
  }
  if (ok) return;
  const sel = window.getSelection();
  if (!sel?.rangeCount) return;
  const range = sel.getRangeAt(0);
  range.deleteContents();
  const tpl = document.createElement("template");
  tpl.innerHTML = html;
  const last = tpl.content.lastChild;
  range.insertNode(tpl.content);
  if (last) {
    range.setStartAfter(last);
    range.collapse(true);
    sel.removeAllRanges();
    sel.addRange(range);
  }
}

export function deleteSelection() {
  let ok = false;
  try {
    ok = document.execCommand("delete", false);
  } catch {
    ok = false;
  }
  if (!ok) window.getSelection()?.getRangeAt(0).deleteContents();
}

/** Курсор в текстовом узле внутри поля. */
export function caretInText(root: HTMLElement): { node: Text; offset: number } | null {
  const sel = window.getSelection();
  if (!sel?.isCollapsed || !sel.anchorNode) return null;
  const node = sel.anchorNode;
  if (node.nodeType !== Node.TEXT_NODE || !root.contains(node)) return null;
  return { node: node as Text, offset: sel.anchorOffset };
}

/** Чип прямо перед курсором (dir −1) или после него (dir 1). */
export function chipNextToCaret(root: HTMLElement, dir: -1 | 1): HTMLElement | null {
  const sel = window.getSelection();
  if (!sel?.isCollapsed || !sel.anchorNode || !root.contains(sel.anchorNode)) return null;
  const node = sel.anchorNode;
  const off = sel.anchorOffset;
  let sib: Node | null | undefined;
  if (node.nodeType === Node.TEXT_NODE) {
    const data = (node as Text).data;
    // Между курсором и чипом могут быть только невидимые пробелы.
    if (!blank(dir < 0 ? data.slice(0, off) : data.slice(off))) return null;
    sib = dir < 0 ? node.previousSibling : node.nextSibling;
  } else {
    sib = dir < 0 ? node.childNodes[off - 1] : node.childNodes[off];
  }
  return isChip(sib) ? sib : null;
}
