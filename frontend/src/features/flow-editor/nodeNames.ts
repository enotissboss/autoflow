import type { BlockCatalog } from "./blockCatalog";
import type { BlockFlowNode } from "./graphConvert";
import { nodeLabel } from "./selection";
import { describeTemplateFor } from "./templates";

/** id узла (n5) с необязательным путём (n5.message.photo.file_id) в тексте ошибки. */
const NODE_REF = /\b([A-Za-z][A-Za-z_-]*\d+)((?:\.[A-Za-z0-9_-]+)*)/g;

/**
 * Тексты сервера и executor называют блоки по id: «Нет данных узла n5», «Не найдено поле
 * n1.message.text». Для людей — названия: «Нет данных узла «Запрос к ИИ»», «… «Текст сообщения»
 * из «Сообщение в Telegram»». Незнакомые id (удалённые блоки) остаются как есть.
 */
export function humanizeNodeIds(text: string, nodes: BlockFlowNode[], blocks: BlockCatalog): string {
  const describe = describeTemplateFor(nodes, blocks);
  const known = (id: string) => nodes.some((n) => n.id === id);
  // «Шаг «Запрос к ИИ» (n5): …» — название уже есть, id в скобках лишний.
  const withoutIds = text.replace(/ \(([A-Za-z][A-Za-z_-]*\d+)\)/g, (whole, id: string) =>
    known(id) ? "" : whole,
  );
  return withoutIds.replace(NODE_REF, (whole, id: string, rest: string) => {
    if (!known(id)) return whole;
    const path = rest.slice(1);
    if (!path) return `«${nodeLabel(id, nodes, blocks)}»`;
    const d = describe(id, path, whole);
    return `«${d.label}» из «${d.source}»`;
  });
}
