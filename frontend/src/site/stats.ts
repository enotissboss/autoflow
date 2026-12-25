/** Блоков на схеме — реальное число для обложки (тест сверяет с docs/blocks.json). */
export const BLOCK_COUNT = 101;

/** «4 готовых шаблона», «7 готовых шаблонов», «21 готовый шаблон» — подпись числа на обложке. */
export function templatesLabel(count: number): string {
  const ten = count % 10;
  const hundred = count % 100;
  if (ten === 1 && hundred !== 11) return "готовый шаблон";
  if (ten >= 2 && ten <= 4 && (hundred < 12 || hundred > 14)) return "готовых шаблона";
  return "готовых шаблонов";
}
