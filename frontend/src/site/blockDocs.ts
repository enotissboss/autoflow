/**
 * Где в Docs описан блок — для «?» в палитре и настройках. Без импорта Docs, чтобы справка
 * не попала в бандл редактора; разбивка та же, что у backend/allautimize/tools/export_blocks.py
 * (тест сверяет со справочником).
 */
const BY_PREFIX: Record<string, string> = {
  telegram: "telegram",
  condition: "conditions",
  google_sheets: "google-sheets",
  data: "data",
  flow: "data",
  transform: "data",
  crypto: "crypto",
  browser: "browser",
  ai: "ai",
  http: "integrations",
  email: "integrations",
  bitrix24: "integrations",
  notion: "integrations",
  amocrm: "integrations",
  metrika: "integrations",
};

export function blockDocsPath(block: { type: string; category: string }): string {
  const page = block.category === "trigger" ? "triggers" : (BY_PREFIX[block.type.split(".")[0]] ?? "data");
  return `/docs/blocks/${page}#${block.type.replace(/\./g, "-")}`;
}
