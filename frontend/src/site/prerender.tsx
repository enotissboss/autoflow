import { renderToString } from "react-dom/server";
import { Route, Routes } from "react-router-dom";
import { StaticRouter } from "react-router-dom/server";
import { CHANGELOG_DESCRIPTION, CHANGELOG_TITLE, ChangelogPage } from "./ChangelogPage";
import { DocsPage } from "./DocsPage";
import { DEFAULT_DOC, DOC_ORDER, getArticle } from "./docsContent";
import { Landing, LANDING_DESCRIPTION, LANDING_TITLE } from "./Landing";
import { PrerenderContext } from "./motion";

/**
 * Пререндер обложки, Docs и «Что нового» при сборке (scripts/prerender.mjs): готовый HTML для быстрой первой
 * отрисовки, поисковиков и превью ссылок в Telegram. В браузере страницу затем рисует обычный React.
 */
export type PrerenderPage = { url: string; title: string; description: string };

export function pages(): PrerenderPage[] {
  const doc = (slug: string, url: string): PrerenderPage => {
    const a = getArticle(slug)!;
    return { url, title: `${a.title} — AutoFlow Docs`, description: a.text.slice(0, 160) };
  };
  return [
    { url: "/", title: LANDING_TITLE, description: LANDING_DESCRIPTION },
    doc(DEFAULT_DOC, "/docs"),
    ...DOC_ORDER.map((d) => doc(d.slug, `/docs/${d.slug}`)),
    { url: "/changelog", title: CHANGELOG_TITLE, description: CHANGELOG_DESCRIPTION },
  ];
}

export function render(url: string): string {
  return renderToString(
    <PrerenderContext.Provider value={true}>
      <StaticRouter location={url}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/docs/*" element={<DocsPage />} />
          <Route path="/changelog" element={<ChangelogPage />} />
        </Routes>
      </StaticRouter>
    </PrerenderContext.Provider>,
  );
}
