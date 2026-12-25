import { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { useSignedIn } from "../api/session";
import { changesLabel, CURRENT, fixesLabel, RELEASES, releaseAnchor, releaseDate, totals, type Release } from "./changelog";
import { usePageMeta } from "./meta";
import { EnterButton, SiteLogo } from "./SiteLogo";
import "@fontsource-variable/inter/wght.css";
import "./site.css";

export const CHANGELOG_TITLE = "Что нового — AutoFlow";
export const CHANGELOG_DESCRIPTION = `История версий AutoFlow: текущая ${CURRENT.version} «${CURRENT.name}». Новые возможности и исправленные ошибки каждой версии.`;

/** «Что нового»: лента версий сверху вниз; у каждой — название, главное и «Все изменения». */
export function ChangelogPage() {
  const signedIn = useSignedIn();
  const location = useLocation();
  const sum = totals();
  usePageMeta(CHANGELOG_TITLE, CHANGELOG_DESCRIPTION);

  // Ссылка на версию (#v0-10-0) — сразу к ней, с раскрытыми изменениями.
  useEffect(() => {
    const id = decodeURIComponent(location.hash.slice(1));
    const target = id ? document.getElementById(id) : null;
    if (target) {
      target.querySelector("details")?.setAttribute("open", "");
      target.scrollIntoView();
    } else window.scrollTo(0, 0);
  }, [location.hash]);

  return (
    <div className="site site-docs">
      <header className="docs-top">
        <SiteLogo suffix="Что нового" />
        <nav className="docs-top-actions cl-top-actions">
          <Link to="/" className="site-link">
            На главную
          </Link>
          <Link to="/docs" className="site-link">
            Docs
          </Link>
          <EnterButton signedIn={signedIn} small />
        </nav>
      </header>
      <main className="cl-page">
        <h1>Что нового</h1>
        <p className="cl-lead">
          Сейчас AutoFlow {CURRENT.version} — сервис в активной разработке: до версии 1.0 новые возможности выходят
          почти каждый день.
        </p>
        <dl className="cl-totals">
          <div>
            <dt>Версий</dt>
            <dd>{sum.versions}</dd>
          </div>
          <div>
            <dt>Изменений</dt>
            <dd>{sum.features}</dd>
          </div>
          <div>
            <dt>Исправлено ошибок</dt>
            <dd>{sum.fixes}</dd>
          </div>
        </dl>
        <ol className="cl-list">
          {RELEASES.map((r) => (
            <ReleaseCard key={r.version} release={r} current={r === CURRENT} />
          ))}
        </ol>
      </main>
    </div>
  );
}

function ReleaseCard({ release: r, current }: { release: Release; current: boolean }) {
  const id = releaseAnchor(r.version);
  const fixes = r.fixes.length;
  return (
    <li id={id} className={`cl-release${current ? " is-current" : ""}`}>
      <div className="cl-rail" aria-hidden="true">
        <i />
      </div>
      <article className="cl-card">
        <header className="cl-head">
          <a href={`#${id}`} className="cl-version">
            {r.version}
          </a>
          {current && <span className="cl-current">текущая</span>}
          <time dateTime={r.date}>{releaseDate(r.date)}</time>
        </header>
        <h2>{r.name}</h2>
        <p className="cl-summary">{r.summary}</p>
        <ul className="cl-highlights">
          {r.highlights.map((h) => (
            <li key={h}>{h}</li>
          ))}
        </ul>
        <div className="cl-badges">
          {r.changes.length > 0 && (
            <span className="cl-badge">✦ {changesLabel(r.changes.reduce((n, s) => n + s.items.length, 0))}</span>
          )}
          <span className={`cl-badge${fixes ? " cl-badge--fix" : ""}`}>
            🐞 {fixes ? fixesLabel(fixes) : "без исправлений"}
          </span>
        </div>
        <details className="cl-details">
          <summary>Все изменения</summary>
          {r.changes.map((s) => (
            <section key={s.title}>
              <h3>{s.title}</h3>
              <ul>
                {s.items.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>
          ))}
          {fixes > 0 && (
            <section>
              <h3>Исправлено: {fixesLabel(fixes)}</h3>
              <ul className="cl-fixes">
                {r.fixes.map((f) => (
                  <li key={f}>{f}</li>
                ))}
              </ul>
            </section>
          )}
        </details>
      </article>
    </li>
  );
}
