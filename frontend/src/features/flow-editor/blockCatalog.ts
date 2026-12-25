import type { BlockDefinition } from "../../api/types";

/**
 * Каталог блоков по типу и версии. В каталоге бывает несколько версий одного типа
 * (schedule.daily v1 и v2): узел ищет свою версию — `blockOf`, новые узлы берут последнюю.
 * Ключи: «type@version» — точная версия, «type» — последняя.
 */
export type BlockCatalog = Map<string, BlockDefinition>;

export function buildCatalog(blocks: BlockDefinition[]): BlockCatalog {
  const catalog: BlockCatalog = new Map();
  for (const b of blocks) {
    catalog.set(`${b.type}@${b.version}`, b);
    const latest = catalog.get(b.type);
    if (!latest || latest.version < b.version) catalog.set(b.type, b);
  }
  return catalog;
}

/** Блок узла: точная версия; без версии — последняя. */
export function blockOf(catalog: BlockCatalog, type: string, version?: number): BlockDefinition | undefined {
  return catalog.get(version === undefined ? type : `${type}@${version}`);
}

/** Только последние версии — для палитры: новые узлы создаются из них. */
export function latestBlocks(blocks: BlockDefinition[]): BlockDefinition[] {
  const catalog = buildCatalog(blocks);
  return blocks.filter((b) => catalog.get(b.type) === b);
}

/**
 * Выходы узла: обычные — из определения блока; у «Развилки», «ИИ разложит», «Вопроса с кнопками» —
 * из списка в настройках (port_options): <prefix>1… с подписями-элементами, затем extra.
 */
export function portsOf(def: BlockDefinition, settings: Record<string, unknown>): { id: string; title: string }[] {
  const options = def.port_options;
  if (!options) return def.ports;
  const items = settings[options.setting];
  const titles = Array.isArray(items) ? items.map((x) => String(x ?? "")) : [];
  return [
    ...titles.slice(0, options.limit).map((title, i) => ({
      id: `${options.prefix}${i + 1}`,
      title: title.trim() || `Вариант ${i + 1}`,
    })),
    ...options.extra,
  ];
}
