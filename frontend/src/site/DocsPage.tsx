import { useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { Link, NavLink, useLocation, useNavigate, useParams } from "react-router-dom";
import { DEFAULT_DOC, DOC_ORDER, DOCS_NAV, getArticle, searchDocs } from "./docsContent";
import { usePageMeta } from "./meta";
import { useSignedIn } from "../api/session";
import { EnterButton, SiteLogo } from "./SiteLogo";
import "@fontsource-variable/inter/wght.css";
import "./site.css";

/** Docs (ТЗ «удобство», п. 7): слева разделы, в центре статья, справа оглавление; поиск — Ctrl+K. */
export function DocsPage() {
  const params = useParams();
  const slug = params["*"] || DEFAULT_DOC;
  const article = getArticle(slug);
  const navigate = useNavigate();
  const location = useLocation();
  const signedIn = useSignedIn();
  const [searchOpen, setSearchOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const body = useRef<HTMLDivElement>(null);

  usePageMeta(
    article ? `${article.title} — AutoFlow Docs` : "Страница не найдена — AutoFlow Docs",
    article?.text.slice(0, 160) ?? "",
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Переход по статье: к якорю или наверх; меню на телефоне закрывается.
  useEffect(() => {
    setMenuOpen(false);
    const id = decodeURIComponent(location.hash.slice(1));
    const target = id ? document.getElementById(id) : null;
    if (target) target.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [location.pathname, location.hash]);

  // «На этой странице»: подсвечиваем раздел, который сейчас на экране.
  useEffect(() => {
    if (!article?.headings.length || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: "-80px 0px -70% 0px" },
    );
    for (const h of article.headings) {
      const el = document.getElementById(h.id);
      if (el) observer.observe(el);
    }
    return () => observer.disconnect();
  }, [article]);

  // Ссылки внутри статьи — без перезагрузки страницы.
  const onArticleClick = (e: MouseEvent<HTMLDivElement>) => {
    const a = (e.target as HTMLElement).closest("a[data-internal]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    navigate(a.getAttribute("href")!);
  };

  const index = DOC_ORDER.findIndex((d) => d.slug === slug);
  const prev = index > 0 ? DOC_ORDER[index - 1] : null;
  const next = index >= 0 && index < DOC_ORDER.length - 1 ? DOC_ORDER[index + 1] : null;

  return (
    <div className="site site-docs">
      <header className="docs-top">
        <button className="docs-menu-btn" aria-label="Разделы" onClick={() => setMenuOpen((v) => !v)}>
          ☰
        </button>
        <SiteLogo suffix="Docs" />
        <button className="docs-search" onClick={() => setSearchOpen(true)}>
          <span>⌕ Поиск по документации</span>
          <kbd>Ctrl K</kbd>
        </button>
        <nav className="docs-top-actions">
          <Link to="/" className="site-link">
            На главную
          </Link>
          <EnterButton signedIn={signedIn} small />
        </nav>
      </header>
      <div className="docs-body">
        <aside className={`docs-sidebar${menuOpen ? " is-open" : ""}`} aria-label="Разделы документации">
          {DOCS_NAV.map((section) => (
            <div key={section.title} className="docs-nav-group">
              <div className="docs-nav-title">{section.title}</div>
              {section.items.map((item) => (
                <NavLink
                  key={item.slug}
                  to={`/docs/${item.slug}`}
                  className={({ isActive }) =>
                    `docs-nav-link${isActive || (item.slug === DEFAULT_DOC && !params["*"]) ? " is-active" : ""}`
                  }
                  end
                >
                  {item.title}
                </NavLink>
              ))}
            </div>
          ))}
        </aside>
        <main className="docs-article">
          {article ? (
            <>
              <div className="docs-crumbs">
                {article.section} / {article.title}
              </div>
              <h1>{article.title}</h1>
              <div
                ref={body}
                className="doc-content"
                onClick={onArticleClick}
                dangerouslySetInnerHTML={{ __html: article.html }}
              />
              <nav className="docs-pager">
                {prev ? (
                  <Link to={`/docs/${prev.slug}`} className="docs-pager-link">
                    <small>← Назад</small>
                    <span>{prev.title}</span>
                  </Link>
                ) : (
                  <span />
                )}
                {next && (
                  <Link to={`/docs/${next.slug}`} className="docs-pager-link docs-pager-link--next">
                    <small>Дальше →</small>
                    <span>{next.title}</span>
                  </Link>
                )}
              </nav>
            </>
          ) : (
            <>
              <h1>Страница не найдена</h1>
              <p>
                Такой статьи нет. Откройте <Link to="/docs">оглавление</Link> или воспользуйтесь поиском.
              </p>
            </>
          )}
        </main>
        <aside className="docs-toc" aria-label="На этой странице">
          {article && article.headings.length > 1 && (
            <>
              <div className="docs-nav-title">На этой странице</div>
              {article.headings.map((h) => (
                <a key={h.id} href={`#${h.id}`} className={active === h.id ? "is-active" : undefined}>
                  {h.text}
                </a>
              ))}
            </>
          )}
        </aside>
      </div>
      {searchOpen && <DocsSearch onClose={() => setSearchOpen(false)} />}
    </div>
  );
}

function DocsSearch({ onClose }: { onClose: () => void }) {
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const hits = useMemo(() => searchDocs(query), [query]);
  const navigate = useNavigate();
  const open = (i: number) => {
    const hit = hits[i];
    if (!hit) return;
    onClose();
    navigate(`/docs/${hit.slug}${hit.anchor ? `#${hit.anchor}` : ""}`);
  };
  return (
    <div className="docs-search-backdrop" onClick={onClose} role="presentation">
      <div
        className="docs-search-box"
        role="dialog"
        aria-label="Поиск по документации"
        onClick={(e) => e.stopPropagation()}
      >
        <input
          autoFocus
          placeholder="Например: таблица, шаблон, роли"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setCursor(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
            else if (e.key === "ArrowDown") setCursor((c) => Math.min(c + 1, hits.length - 1));
            else if (e.key === "ArrowUp") setCursor((c) => Math.max(c - 1, 0));
            else if (e.key === "Enter") open(cursor);
          }}
        />
        <div className="docs-search-hits">
          {query.trim().length >= 2 && hits.length === 0 && (
            <p className="docs-search-empty">Ничего не нашлось</p>
          )}
          {hits.map((h, i) => (
            <button
              key={`${h.slug}-${h.anchor ?? ""}-${i}`}
              className={`docs-search-hit${i === cursor ? " is-active" : ""}`}
              onMouseEnter={() => setCursor(i)}
              onClick={() => open(i)}
            >
              <small>{h.section}</small>
              <strong>{h.title}</strong>
              <span>{h.snippet}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
