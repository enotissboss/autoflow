/**
 * История изменений схемы для «Отменить / Повторить».
 * Хранит снимки целиком: схема маленькая, а снимки проще и надёжнее разностей.
 */
export class History<T> {
  private past: T[] = [];
  private future: T[] = [];

  constructor(
    private current: T,
    private readonly limit = 100,
  ) {}

  get present(): T {
    return this.current;
  }

  get canUndo() {
    return this.past.length > 0;
  }

  get canRedo() {
    return this.future.length > 0;
  }

  /** Новое состояние после правки пользователя. Ветка «Повторить» после этого теряется. */
  commit(next: T) {
    this.past.push(this.current);
    if (this.past.length > this.limit) this.past.shift();
    this.current = next;
    this.future = [];
  }

  /** Шаг назад. null — отменять нечего. */
  undo(): T | null {
    const prev = this.past.pop();
    if (prev === undefined) return null;
    this.future.push(this.current);
    this.current = prev;
    return prev;
  }

  /** Шаг вперёд после отмены. null — повторять нечего. */
  redo(): T | null {
    const next = this.future.pop();
    if (next === undefined) return null;
    this.past.push(this.current);
    this.current = next;
    return next;
  }
}
