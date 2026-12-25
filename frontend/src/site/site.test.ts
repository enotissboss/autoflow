import { describe, expect, it } from "vitest";
import catalog from "../../docs/blocks.json";
import { SCENARIOS } from "../features/scenarios/scenarios";
import { blockDocsPath } from "./blockDocs";
import { BLOCK_COUNT as CATALOG_COUNT, DOC_ORDER, getArticle, searchDocs } from "./docsContent";
import { LANDING_TEMPLATES } from "./Landing";
import { BLOCK_COUNT, templatesLabel } from "./stats";

describe("обложка: только реальные числа", () => {
  it("число блоков совпадает со справочником", () => {
    expect(BLOCK_COUNT).toBe(CATALOG_COUNT);
  });

  it("шаблоны — те же, что в сервисе", () => {
    expect(LANDING_TEMPLATES.map((t) => t.title).sort()).toEqual(SCENARIOS.map((s) => s.title).sort());
  });

  it("число шаблонов на обложке — по списку шаблонов, слово склоняется", () => {
    expect(LANDING_TEMPLATES.length).toBe(SCENARIOS.length);
    expect([1, 4, 7, 11, 12, 21, 22, 25].map(templatesLabel)).toEqual([
      "готовый шаблон",
      "готовых шаблона",
      "готовых шаблонов",
      "готовых шаблонов",
      "готовых шаблонов",
      "готовый шаблон",
      "готовых шаблона",
      "готовых шаблонов",
    ]);
  });
});

describe("Docs", () => {
  it("каждая статья из меню есть и с заголовком", () => {
    for (const d of DOC_ORDER) {
      const a = getArticle(d.slug);
      expect(a, d.slug).not.toBeNull();
      expect(a!.title.length).toBeGreaterThan(1);
    }
  });

  it("«?» у каждого блока ведёт на его раздел справочника", () => {
    for (const section of catalog.sections)
      for (const b of section.blocks) {
        const category = section.slug === "triggers" ? "trigger" : "action";
        const [path, anchor] = blockDocsPath({ type: b.type, category }).split("#");
        expect(path, b.type).toBe(`/docs/blocks/${section.slug}`);
        expect(getArticle(path.slice(6))!.headings.map((h) => h.id)).toContain(anchor);
      }
  });

  it("внутренние ссылки статей ведут на существующие страницы", () => {
    for (const d of DOC_ORDER) {
      const html = getArticle(d.slug)!.html;
      for (const [, href] of html.matchAll(/href="(\/docs\/[^"#]+)/g))
        expect(getArticle(href.slice(6)), `${d.slug} → ${href}`).not.toBeNull();
    }
  });

  it("поиск находит статьи и блоки", () => {
    expect(searchDocs("роли").some((h) => h.slug === "groups")).toBe(true);
    expect(searchDocs("таблиц").some((h) => h.slug === "blocks/google-sheets")).toBe(true);
    expect(searchDocs("я")).toEqual([]);
  });
});
