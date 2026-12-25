/**
 * Скопировать текст в буфер обмена.
 *
 * Clipboard API браузер даёт только на HTTPS и localhost; сервис пока открывается по http, поэтому
 * без него — через скрытое поле и ``execCommand("copy")`` (работает по клику и на http).
 *
 * @returns Скопировалось ли.
 */
export async function copyText(text: string): Promise<boolean> {
  if (window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Нет разрешения — пробуем старый способ.
    }
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  // Вне экрана, но в документе: иначе выделить нельзя; 16px — без увеличения на iPhone.
  area.style.cssText = "position:fixed;top:0;left:-9999px;opacity:0;font-size:16px";
  document.body.appendChild(area);
  const selection = document.getSelection();
  const kept = selection && selection.rangeCount > 0 ? selection.getRangeAt(0) : null;
  // Фокус нужен Safari на iPhone, иначе выделение не копируется.
  const focused = document.activeElement as HTMLElement | null;
  area.focus({ preventScroll: true });
  area.select();
  area.setSelectionRange(0, text.length);
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  area.remove();
  focused?.focus?.({ preventScroll: true });
  if (kept && selection) {
    selection.removeAllRanges();
    selection.addRange(kept);
  }
  return ok;
}
