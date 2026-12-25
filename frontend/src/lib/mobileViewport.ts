/**
 * Safari на iPhone (ТЗ «удобство», п. 8): клавиатура не меняет 100dvh, поэтому нижние панели и поля
 * в них прятались под ней. Видимую высоту отдаём в CSS (--af-visible-height), а поле в фокусе
 * прокручиваем в видимую часть, когда клавиатура уже открылась.
 */
export function watchMobileViewport() {
  const vv = window.visualViewport;
  if (!vv) return;
  const root = document.documentElement;
  const update = () => root.style.setProperty("--af-visible-height", `${Math.round(vv.height)}px`);
  update();
  vv.addEventListener("resize", update);
  vv.addEventListener("scroll", update);

  if (!window.matchMedia("(pointer: coarse)").matches) return;
  document.addEventListener("focusin", (e) => {
    const el = e.target;
    if (!(el instanceof HTMLElement) || !el.matches("input, textarea, select, [contenteditable]")) return;
    // Клавиатура выезжает ~300 мс; после неё — поле в центр видимой части.
    window.setTimeout(() => el.scrollIntoView({ block: "center", behavior: "smooth" }), 320);
  });
}

/** Редактор открыт: щипок масштабирует схему, а не страницу; страница не «пружинит». */
export function lockPageGestures(): () => void {
  const stop = (e: Event) => e.preventDefault();
  document.body.classList.add("af-editor-open");
  // gesture* — нестандартные события Safari: без preventDefault он увеличивает всю страницу.
  document.addEventListener("gesturestart", stop);
  document.addEventListener("gesturechange", stop);
  return () => {
    document.body.classList.remove("af-editor-open");
    document.removeEventListener("gesturestart", stop);
    document.removeEventListener("gesturechange", stop);
  };
}
