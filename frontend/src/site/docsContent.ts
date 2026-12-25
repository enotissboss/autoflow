import { Marked } from "marked";
import catalog from "../../docs/blocks.json";

/**
 * Docs (ТЗ «удобство», п. 7): статьи — Markdown в frontend/docs, справочник блоков — из
 * frontend/docs/blocks.json (выгружается из реестра бэкенда, тест следит за свежестью).
 */

export type DocLink = { slug: string; title: string };
export type DocSection = { title: string; items: DocLink[] };
export type Heading = { id: string; text: string };
export type Article = {
  slug: string;
  title: string;
  /** Раздел для «хлебных крошек». */
  section: string;
  html: string;
  headings: Heading[];
  /** Текст без разметки — для поиска и описания страницы. */
  text: string;
};

type CatalogBlock = {
  type: string;
  version: number;
  title: string;
  description: string;
  credential_type: string | null;
  settings: { name: string; title: string; description: string; required: boolean }[];
  outputs: { path: string; title: string }[];
  ports: { id: string; title: string }[];
};
type Catalog = { count: number; sections: { slug: string; title: string; blocks: CatalogBlock[] }[] };
const blocks = catalog as Catalog;

/** Сколько блоков на схеме (обложка берёт копию из stats.ts — тест сверяет). */
export const BLOCK_COUNT = blocks.count;

export const DOCS_NAV: DocSection[] = [
  {
    title: "Начало",
    items: [
      { slug: "intro", title: "Что такое AutoFlow" },
      { slug: "first-automation", title: "Первая автоматизация" },
      { slug: "access", title: "Вход и доступ" },
    ],
  },
  {
    title: "Редактор",
    items: [
      { slug: "editor", title: "Схема и блоки" },
      { slug: "templates", title: "Данные и шаблоны {{ }}" },
      { slug: "versions", title: "Версии и публикация" },
    ],
  },
  {
    title: "Блоки",
    items: blocks.sections.map((s) => ({ slug: `blocks/${s.slug}`, title: s.title })),
  },
  {
    title: "Команда",
    items: [
      { slug: "groups", title: "Группы и роли" },
      { slug: "group-credentials", title: "Подключения группы" },
      { slug: "collab", title: "Совместная правка" },
    ],
  },
  {
    title: "Ещё",
    items: [
      { slug: "assistant", title: "Помощь ИИ" },
      { slug: "runs", title: "Запуски и ошибки" },
      { slug: "limits", title: "Лимиты" },
      { slug: "faq", title: "FAQ" },
    ],
  },
];

export const DOC_ORDER: DocLink[] = DOCS_NAV.flatMap((s) => s.items);
export const DEFAULT_DOC = "intro";

const sources = import.meta.glob("../../docs/*.md", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;
const markdown = (slug: string) => sources[`../../docs/${slug}.md`];

const CREDENTIAL_NAMES: Record<string, string> = {
  telegram_bot: "Telegram-бот",
  telegram: "Telegram-бот или аккаунт",
  telegram_user: "Telegram-аккаунт",
  api_key: "API-ключ",
  email: "Почта",
  bitrix24: "Bitrix24",
  notion: "Notion",
  amocrm: "amoCRM",
  yandex_metrika: "Яндекс.Метрика",
  google_service_account: "Google: сервисный аккаунт",
  openrouter: "OpenRouter",
};

/** id заголовка: латиница и кириллица, пробелы → дефис. */
export function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/<[^>]+>/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/g, "");
}

const escapeHtml = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function render(md: string): { html: string; headings: Heading[]; title: string } {
  const headings: Heading[] = [];
  let title = "";
  const marked = new Marked({
    gfm: true,
    renderer: {
      heading({ tokens, depth }) {
        const text = this.parser.parseInline(tokens);
        if (depth === 1) {
          title = text.replace(/<[^>]+>/g, "");
          return "";
        }
        const id = slugify(text);
        if (depth === 2) headings.push({ id, text: text.replace(/<[^>]+>/g, "") });
        return `<h${depth} id="${id}">${text}</h${depth}>`;
      },
      blockquote({ tokens }) {
        return `<div class="doc-callout">${this.parser.parse(tokens)}</div>`;
      },
      link({ href, tokens }) {
        const text = this.parser.parseInline(tokens);
        const external = /^https?:/.test(href);
        return external
          ? `<a href="${href}" target="_blank" rel="noopener">${text}</a>`
          : `<a href="${href}" data-internal>${text}</a>`;
      },
      table(token) {
        // Таблица во обёртке: на телефоне прокручивается сама, а не вся страница.
        const head = token.header.map((c) => `<th>${this.parser.parseInline(c.tokens)}</th>`).join("");
        const rows = token.rows
          .map((r) => `<tr>${r.map((c) => `<td>${this.parser.parseInline(c.tokens)}</td>`).join("")}</tr>`)
          .join("");
        return `<div class="doc-table"><table><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
      },
    },
  });
  const html = marked.parse(md, { async: false }) as string;
  return { html, headings, title };
}

function blockPage(slug: string): { title: string; html: string; headings: Heading[]; text: string } | null {
  const section = blocks.sections.find((s) => s.slug === slug);
  if (!section) return null;
  const parts: string[] = [];
  const headings: Heading[] = [];
  const text: string[] = [];
  parts.push(
    `<p class="doc-lead">Блоки раздела «${escapeHtml(section.title)}»: что делает каждый, какие у него настройки и какие данные он отдаёт дальше по схеме. Справочник собирается из самих блоков сервиса.</p>`,
  );
  for (const b of section.blocks) {
    const id = b.type.replace(/\./g, "-");
    headings.push({ id, text: b.title });
    text.push(b.title, b.description);
    parts.push(`<h2 id="${id}">${escapeHtml(b.title)}</h2>`);
    parts.push(`<p>${escapeHtml(b.description)}</p>`);
    if (b.credential_type)
      parts.push(
        `<p class="doc-meta">Нужно подключение: «${escapeHtml(CREDENTIAL_NAMES[b.credential_type] ?? b.credential_type)}»</p>`,
      );
    if (b.settings.length) {
      // Названия настроек уже говорят сами за себя; пояснение — только там, где оно есть.
      const items = b.settings
        .map(
          (s) =>
            `<li><strong>${escapeHtml(s.title)}</strong>${s.required ? ' <span class="doc-req">обязательно</span>' : ""}${s.description ? ` — ${escapeHtml(s.description)}` : ""}</li>`,
        )
        .join("");
      parts.push(`<h3>Настройки</h3><ul class="doc-settings">${items}</ul>`);
    }
    const outs = b.outputs.filter((o) => o.title);
    if (outs.length) {
      parts.push(`<h3>Выходы блока</h3>`);
      const nodeId = section.slug === "triggers" ? "n1" : "n2";
      parts.push(
        `<div class="doc-code">${outs
          .slice(0, 12)
          .map(
            (o) =>
              `<div><code>{{ ${nodeId}.${escapeHtml(o.path)} }}</code> — ${escapeHtml(o.title.charAt(0).toLowerCase() + o.title.slice(1))}</div>`,
          )
          .join("")}</div>`,
      );
    }
    const extra = b.ports.filter((p) => p.id !== "default");
    if (extra.length)
      parts.push(
        `<p class="doc-meta">Выходы-стрелки: ${extra.map((p) => `«${escapeHtml(p.title)}»`).join(", ")}</p>`,
      );
  }
  return { title: section.title, html: parts.join("\n"), headings, text: text.join(" ") };
}

const sectionOf = (slug: string) => DOCS_NAV.find((s) => s.items.some((i) => i.slug === slug))?.title ?? "";
const cache = new Map<string, Article | null>();

/** Статья по адресу /docs/<slug>; ``null`` — нет такой. */
export function getArticle(slug: string): Article | null {
  if (cache.has(slug)) return cache.get(slug)!;
  let article: Article | null = null;
  if (slug.startsWith("blocks/")) {
    const page = blockPage(slug.slice(7));
    if (page) article = { slug, section: "Блоки", ...page };
  } else {
    const md = markdown(slug);
    if (md !== undefined) {
      const { html, headings, title } = render(md);
      const text = md
        .replace(/```[\s\S]*?```/g, " ")
        .replace(/[#>*|`[\]()-]/g, " ")
        .replace(/\s+/g, " ")
        .trim();
      article = { slug, title, section: sectionOf(slug), html, headings, text };
    }
  }
  cache.set(slug, article);
  return article;
}

/** Где в Docs описан блок: `/docs/blocks/telegram#telegram-send_message`. */
export function blockDocPath(type: string): string | null {
  const section = blocks.sections.find((s) => s.blocks.some((b) => b.type === type));
  return section ? `/docs/blocks/${section.slug}#${type.replace(/\./g, "-")}` : null;
}

export type SearchHit = { slug: string; title: string; section: string; snippet: string; anchor?: string };

/** Поиск по всем статьям и блокам: заголовок важнее текста. */
export function searchDocs(query: string, limit = 8): SearchHit[] {
  const q = query.trim().toLowerCase();
  if (q.length < 2) return [];
  const hits: (SearchHit & { score: number })[] = [];
  for (const link of DOC_ORDER) {
    const a = getArticle(link.slug);
    if (!a) continue;
    if (link.slug.startsWith("blocks/")) {
      const section = blocks.sections.find((s) => `blocks/${s.slug}` === link.slug)!;
      for (const b of section.blocks) {
        const hay = `${b.title} ${b.description}`.toLowerCase();
        const at = hay.indexOf(q);
        if (at >= 0)
          hits.push({
            slug: link.slug,
            title: b.title,
            section: `Блоки · ${section.title}`,
            snippet: b.description,
            anchor: b.type.replace(/\./g, "-"),
            score: b.title.toLowerCase().includes(q) ? 2 : 1,
          });
      }
      continue;
    }
    const inTitle = a.title.toLowerCase().includes(q);
    const at = a.text.toLowerCase().indexOf(q);
    if (!inTitle && at < 0) continue;
    const from = Math.max(0, at - 40);
    hits.push({
      slug: a.slug,
      title: a.title,
      section: a.section,
      snippet: at >= 0 ? (from > 0 ? "…" : "") + a.text.slice(from, from + 120) + "…" : a.text.slice(0, 120),
      score: inTitle ? 3 : 1,
    });
  }
  return hits.sort((x, y) => y.score - x.score).slice(0, limit);
}
