import { Button, Popover, Stack } from "@mantine/core";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type FormEvent,
  type KeyboardEvent,
  type MouseEvent,
} from "react";
import {
  filterOptions,
  type DataKind,
  type DescribeTemplate,
  type TemplateOption,
} from "../flow-editor/templates";
import {
  buildFragment,
  chipAround,
  caretInText,
  chipNextToCaret,
  deleteSelection,
  fragmentHtml,
  insertHtml,
  placeCaretAtEnd,
  REMOVE_ATTR,
} from "./chipDom";
import { DataList } from "./DataList";
import { CHIP_ATTR, parseTemplate, serializeDom, ZWSP } from "./templateString";

type Props = {
  id: string;
  value: string;
  onChange: (value: string) => void;
  onBlur?: () => void;
  onFocus?: () => void;
  options: TemplateOption[];
  describe: DescribeTemplate;
  /** Какие данные ждёт поле: список сначала показывает только подходящие. */
  kind: DataKind;
  disabled?: boolean;
  invalid?: boolean;
  placeholder?: string;
  ariaLabel?: string;
};

type Menu = { mode: "button" | "typed"; query: string } | null;
/** Где набран «{» или «/», открывший список: этот символ и набранное после него заменяет чип. */
type Trigger = { node: Text; offset: number; char: string };

/**
 * Строковое поле, где шаблоны {{ n1.message.text }} показаны чипами «💬 Текст сообщения · Сообщение
 * в Telegram». Текст вокруг редактируется как обычно; чип убирается крестиком или Backspace.
 * Список данных открывает кнопка «+ Данные из прошлых блоков», а также «{» или «/» при наборе.
 */
export function ChipInput({
  id,
  value,
  onChange,
  onBlur,
  onFocus,
  options,
  describe,
  kind,
  disabled,
  invalid,
  placeholder,
  ariaLabel,
}: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState<Menu>(null);
  const [active, setActive] = useState(0);
  const [showAll, setShowAll] = useState(false);
  const trigger = useRef<Trigger | null>(null);
  const savedRange = useRef<Range | null>(null);
  const rendered = useRef<string | null>(null);

  const items = useMemo(
    () => (menu ? filterOptions(options, kind, showAll, menu.query) : []),
    [menu, options, kind, showAll],
  );

  // Подписи чипов зависят от схемы (названия блоков, данные запуска): при их смене перерисовываем.
  const chipsKey = useMemo(
    () =>
      parseTemplate(value)
        .filter((s) => s.kind === "chip")
        .map((s) => {
          const i = describe(s.nodeId, s.path, s.raw);
          return `${i.icon}${i.label}${i.source}${i.sample}`;
        })
        .join("|"),
    [value, describe],
  );
  const renderKey = `${chipsKey}#${disabled ? 1 : 0}`;

  const render = useCallback(
    (v: string) => {
      const el = ref.current;
      if (!el) return;
      el.replaceChildren(buildFragment(v, describe, !disabled));
      rendered.current = renderKey;
    },
    [describe, disabled, renderKey],
  );

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const same = serializeDom(el) === value;
    const focused = document.activeElement === el;
    // Пока человек печатает, не трогаем содержимое: подписи обновятся, когда он уйдёт из поля.
    if (same && (rendered.current === renderKey || focused)) return;
    render(value);
    if (focused) placeCaretAtEnd(el);
  }, [value, renderKey, render]);

  // Запоминаем место курсора: кнопка списка вставляет чип туда, где он был.
  useEffect(() => {
    const onSelection = () => {
      const sel = window.getSelection();
      const el = ref.current;
      if (!el || !sel?.rangeCount || !el.contains(sel.anchorNode)) return;
      // Курсор внутри чипа печатать не даёт: ставим его сразу за чипом.
      const chip = sel.isCollapsed ? chipAround(el, sel.anchorNode) : null;
      if (chip) {
        const r = document.createRange();
        if (chip.nextSibling instanceof Text) r.setStart(chip.nextSibling, chip.nextSibling.length ? 1 : 0);
        else r.setStartAfter(chip);
        r.collapse(true);
        sel.removeAllRanges();
        sel.addRange(r);
        return;
      }
      savedRange.current = sel.getRangeAt(0).cloneRange();
    };
    document.addEventListener("selectionchange", onSelection);
    return () => document.removeEventListener("selectionchange", onSelection);
  }, []);

  const emit = () => {
    const el = ref.current;
    if (!el) return;
    const v = serializeDom(el);
    if (v !== value) onChange(v);
  };

  const close = () => {
    setMenu(null);
    trigger.current = null;
  };

  const open = (mode: "button" | "typed") => {
    setMenu({ mode, query: "" });
    setActive(0);
    setShowAll(false);
  };

  const pick = (opt: TemplateOption) => {
    const el = ref.current;
    if (!el) return;
    el.focus();
    const sel = window.getSelection();
    if (!sel) return;
    let range: Range | null = null;
    const t = trigger.current;
    if (menu?.mode === "typed" && t && el.contains(t.node)) {
      // Заменяем «{» / «/» и набранный после него поиск.
      const caret = caretInText(el);
      range = document.createRange();
      range.setStart(t.node, t.offset);
      range.setEnd(t.node, caret?.node === t.node ? Math.max(caret.offset, t.offset + 1) : t.offset + 1);
    } else if (savedRange.current && el.contains(savedRange.current.startContainer)) {
      range = savedRange.current;
    }
    sel.removeAllRanges();
    if (range) sel.addRange(range);
    else placeCaretAtEnd(el);
    const frag = buildFragment(opt.value, describe);
    insertHtml(fragmentHtml(frag));
    close();
    emit();
  };

  const removeChip = (chip: HTMLElement) => {
    const el = ref.current;
    const sel = window.getSelection();
    if (!el || !sel) return;
    el.focus();
    const r = document.createRange();
    r.selectNode(chip);
    sel.removeAllRanges();
    sel.addRange(r);
    deleteSelection();
    emit();
  };

  const onInput = (e: FormEvent<HTMLDivElement>) => {
    emit();
    const el = ref.current!;
    const ne = e.nativeEvent as InputEvent;
    const caret = caretInText(el);
    // Последний введённый символ: при вставке строкой (автоввод, IME) data — несколько символов.
    const ch = ne.inputType === "insertText" ? ne.data?.slice(-1) : undefined;
    if ((ch === "{" || ch === "/") && caret && caret.offset > 0 && caret.node.data[caret.offset - 1] === ch) {
      const before = caret.node.data[caret.offset - 2];
      // «/» внутри слова (ссылки, дроби) не открывает список, «{{» — человек пишет шаблон руками.
      const opens =
        ch === "{" ? before !== "{" : before === undefined || before === ZWSP || /\s/.test(before);
      if (opens) {
        trigger.current = { node: caret.node, offset: caret.offset - 1, char: ch };
        open("typed");
        return;
      }
    }
    if (!menu) return;
    if (menu.mode === "button") return close();
    const t = trigger.current;
    if (!t || !caret || caret.node !== t.node || caret.offset <= t.offset || t.node.data[t.offset] !== t.char)
      return close();
    const query = t.node.data.slice(t.offset + 1, caret.offset);
    // «{{» — человек пишет шаблон руками.
    if (query.startsWith("{") || query.length > 40) return close();
    setMenu({ mode: "typed", query });
    setActive(0);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const el = ref.current!;
    if (menu) {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        return close();
      }
      if (items.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault();
        const step = e.key === "ArrowDown" ? 1 : -1;
        setActive((a) => (a + step + items.length) % items.length);
        return;
      }
      if (items.length && (e.key === "Enter" || e.key === "Tab")) {
        e.preventDefault();
        return pick(items[Math.min(active, items.length - 1)]);
      }
    }
    if (e.key === "Enter") {
      e.preventDefault();
      // Перенос строки — Shift+Enter; просто Enter в однострочном поле ничего не делает.
      if (e.shiftKey) {
        try {
          document.execCommand("insertLineBreak");
        } catch {
          /* старый браузер: перенос не вставляем */
        }
        emit();
      }
      return;
    }
    if (e.key === "Backspace" || e.key === "Delete") {
      const chip = chipNextToCaret(el, e.key === "Backspace" ? -1 : 1);
      if (chip) {
        e.preventDefault();
        removeChip(chip);
      }
    }
  };

  const onPaste = (e: ClipboardEvent<HTMLDivElement>) => {
    e.preventDefault();
    const text = e.clipboardData.getData("text/plain").replace(/\r\n?/g, "\n");
    if (!text) return;
    insertHtml(fragmentHtml(buildFragment(text, describe)));
    emit();
  };

  // В буфер — строка с шаблонами, а не подписи чипов: вставка в другое поле даст те же чипы.
  const onCopy = (e: ClipboardEvent<HTMLDivElement>, cut: boolean) => {
    const sel = window.getSelection();
    if (!sel?.rangeCount || sel.isCollapsed) return;
    const div = document.createElement("div");
    div.appendChild(sel.getRangeAt(0).cloneContents());
    e.clipboardData.setData("text/plain", serializeDom(div));
    e.preventDefault();
    if (cut) {
      deleteSelection();
      emit();
    }
  };

  const onMouseDown = (e: MouseEvent<HTMLDivElement>) => {
    const x = (e.target as HTMLElement).closest(`[${REMOVE_ATTR}]`);
    const chip = x?.closest<HTMLElement>(`[${CHIP_ATTR}]`);
    if (chip && !disabled) {
      e.preventDefault();
      removeChip(chip);
    }
  };

  const handleBlur = () => {
    close();
    const el = ref.current;
    // Шаблон, набранный руками или вставленный текстом, превращаем в чип.
    if (
      el &&
      [...el.childNodes].some(
        (n) => n.nodeType === Node.TEXT_NODE && /\{\{[^{}]*\}\}/.test(n.textContent ?? ""),
      )
    )
      render(serializeDom(el));
    onBlur?.();
  };

  return (
    <Popover
      opened={!!menu && !disabled}
      onChange={(o) => !o && close()}
      position="bottom-start"
      withinPortal
      shadow="md"
      trapFocus={false}
      returnFocus={false}
    >
      <Popover.Target>
        <Stack gap={4}>
          <div
            ref={ref}
            id={id}
            role="textbox"
            aria-label={ariaLabel}
            aria-invalid={invalid || undefined}
            aria-disabled={disabled || undefined}
            contentEditable={!disabled}
            data-placeholder={placeholder}
            data-empty={value === "" || undefined}
            className="aa-chip-input form-control"
            spellCheck={false}
            onInput={onInput}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            onCopy={(e) => onCopy(e, false)}
            onCut={(e) => onCopy(e, true)}
            onMouseDown={onMouseDown}
            onBlur={handleBlur}
            onFocus={onFocus}
          />
          <Button
            variant="subtle"
            size="compact-xs"
            w="fit-content"
            disabled={disabled}
            // Фокус и курсор остаются в поле: чип встанет туда, где стоял курсор.
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              if (menu) return close();
              trigger.current = null;
              // Фокус в поле: стрелки и Enter выбирают из списка.
              const el = ref.current;
              if (el && document.activeElement !== el) {
                el.focus();
                const sel = window.getSelection();
                const r = savedRange.current;
                if (sel && r && el.contains(r.startContainer)) {
                  sel.removeAllRanges();
                  sel.addRange(r);
                } else placeCaretAtEnd(el);
              }
              open("button");
            }}
          >
            + Данные из прошлых блоков
          </Button>
        </Stack>
      </Popover.Target>
      <Popover.Dropdown p={4} onMouseDown={(e) => e.preventDefault()}>
        <DataList
          options={options}
          items={items}
          kind={kind}
          showAll={showAll}
          onShowAll={() => setShowAll(true)}
          query={menu?.query ?? ""}
          active={active}
          onActive={setActive}
          onPick={pick}
        />
      </Popover.Dropdown>
    </Popover>
  );
}
