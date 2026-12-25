/**
 * Генератор id вида n1, n2… / e1, e2…
 * Счётчик только растёт: id удалённого узла не переиспользуется в этой сессии редактора,
 * потому что на него могут ссылаться шаблоны {{ n3.… }}.
 */
export function createIdGenerator(prefix: string, existing: Iterable<string>) {
  let max = 0;
  const re = new RegExp(`^${prefix}(\\d+)$`);
  for (const id of existing) {
    const m = re.exec(id);
    if (m) max = Math.max(max, Number(m[1]));
  }
  return {
    next: () => `${prefix}${++max}`,
    /** Учитывает id, появившиеся извне (например, после перезагрузки схемы). */
    observe: (ids: Iterable<string>) => {
      for (const id of ids) {
        const m = re.exec(id);
        if (m) max = Math.max(max, Number(m[1]));
      }
    },
  };
}
