// Пререндер обложки и Docs (ТЗ «удобство», п. 7). Запускается после `vite build` (npm run build):
// собирает src/site/prerender.tsx для Node, рендерит каждую страницу и пишет dist/<адрес>/index.html
// с заголовком, описанием, Open Graph и стилями страницы. nginx отдаёт их по try_files $uri/index.html.
import { build } from "vite";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const root = path.resolve(import.meta.dirname, "..");
const dist = path.join(root, "dist");
const ssrOut = path.join(root, "node_modules", ".prerender");

await build({
  root,
  logLevel: "warn",
  build: { ssr: "src/site/prerender.tsx", outDir: ssrOut, emptyOutDir: true },
  ssr: { noExternal: ["framer-motion"] },
});
const { pages, render } = await import(pathToFileURL(path.join(ssrOut, "prerender.js")).href);

// Приложение — прежний index.html: nginx отдаёт его как app.html для всех адресов, кроме обложки и Docs.
fs.copyFileSync(path.join(dist, "index.html"), path.join(dist, "app.html"));
const template = fs.readFileSync(path.join(dist, "site.html"), "utf8");
const manifest = JSON.parse(fs.readFileSync(path.join(dist, ".vite", "manifest.json"), "utf8"));

/** Стили и скрипты чанка страницы — сразу в <head>, без ожидания основного бандла. */
function assetsOf(entry) {
  const seen = new Set();
  const css = new Set();
  const js = new Set();
  const walk = (key) => {
    if (seen.has(key) || !manifest[key]) return;
    seen.add(key);
    const chunk = manifest[key];
    js.add(chunk.file);
    for (const c of chunk.css ?? []) css.add(c);
    for (const i of chunk.imports ?? []) walk(i);
  };
  walk(entry);
  // Что уже подключено в site.html, второй раз не подключаем.
  return [
    ...[...css].filter((f) => !template.includes(f)).map((f) => `<link rel="stylesheet" href="/${f}">`),
    ...[...js].filter((f) => !template.includes(f)).map((f) => `<link rel="modulepreload" href="/${f}">`),
  ].join("\n    ");
}

const escape = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
// Адрес сайта подставляет nginx при отдаче (sub_filter в autoflow-locations.conf): один образ — и для IP, и для домена.
const site = "__AF_ORIGIN__";

for (const page of pages()) {
  const entry = page.url === "/" ? "src/site/Landing.tsx" : "src/site/DocsPage.tsx";
  const head = [
    `<title>${escape(page.title)}</title>`,
    `<meta name="description" content="${escape(page.description)}">`,
    `<link rel="canonical" href="${site}${page.url}">`,
    `<meta property="og:type" content="website">`,
    `<meta property="og:site_name" content="AutoFlow">`,
    `<meta property="og:title" content="${escape(page.title)}">`,
    `<meta property="og:description" content="${escape(page.description)}">`,
    `<meta property="og:url" content="${site}${page.url}">`,
    `<meta property="og:image" content="${site}/og.png">`,
    `<meta property="og:image:width" content="1200">`,
    `<meta property="og:image:height" content="630">`,
    `<meta name="twitter:card" content="summary_large_image">`,
    assetsOf(entry),
  ].join("\n    ");
  const html = template
    .replace(/<title>.*?<\/title>/, head)
    .replace('<div id="root"></div>', `<div id="root">${render(page.url)}</div>`);
  const file = page.url === "/" ? path.join(dist, "index.html") : path.join(dist, page.url, "index.html");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, html);
}
fs.rmSync(path.join(dist, "site.html"));
// Поисковикам: что индексировать (адрес подставит nginx, как в Open Graph).
fs.writeFileSync(
  path.join(dist, "robots.txt"),
  `User-agent: *
Allow: /
Disallow: /api/
Sitemap: ${site}/sitemap.xml
`,
);
fs.writeFileSync(
  path.join(dist, "sitemap.xml"),
  `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${pages()
    .map((p) => `  <url><loc>${site}${p.url}</loc></url>`)
    .join("\n")}
</urlset>
`,
);
console.log(`prerender: ${pages().length} pages`);
