import { useEffect } from "react";

/** Заголовок и описание страницы на клиенте; при пререндере их вписывает scripts/prerender.mjs. */
export function usePageMeta(title: string, description: string) {
  useEffect(() => {
    document.title = title;
    if (description) document.querySelector('meta[name="description"]')?.setAttribute("content", description);
  }, [title, description]);
}
