import { DEFAULT_THEME, findTheme, THEMES, type AppThemeOption, type ThemeId } from "./theme";

/** Сезонная тема сейчас в своём сезоне (месяц — по локальной дате пользователя). */
export function inSeason(option: AppThemeOption, date: Date): boolean {
  return !!option.seasonal?.months.includes(date.getMonth() + 1);
}

/** Тема, которую видно в выборе: обычная — всегда, сезонная — в сезон или если открыта кодом. */
export function isAvailable(option: AppThemeOption, date: Date, unlocked: readonly ThemeId[]): boolean {
  return !option.seasonal || inSeason(option, date) || unlocked.includes(option.id);
}

export function availableThemes(date: Date, unlocked: readonly ThemeId[]): AppThemeOption[] {
  return THEMES.filter((t) => isAvailable(t, date, unlocked));
}

/** Тема по умолчанию на дату: сезонная в свой сезон, иначе «Стилистическая». */
export function defaultTheme(date: Date): ThemeId {
  return THEMES.find((t) => inSeason(t, date))?.id ?? DEFAULT_THEME;
}

/**
 * Какая тема действует. Порядок: выбор на эту сессию (открытая кодом сезонная тема),
 * затем сохранённый выбор, затем тема по умолчанию на дату. Недоступный выбор пропускается.
 */
export function resolveTheme({
  saved,
  sessionPick,
  date,
  unlocked,
}: {
  saved: string | null;
  sessionPick: string | null;
  date: Date;
  unlocked: readonly ThemeId[];
}): ThemeId {
  for (const id of [sessionPick, saved]) {
    const option = findTheme(id);
    if (option && isAvailable(option, date, unlocked)) return option.id;
  }
  return defaultTheme(date);
}

/** Сезонная тема по секретному коду (без учёта регистра и пробелов по краям). */
export function themeByCode(code: string): ThemeId | null {
  const c = code.trim().toLowerCase();
  if (!c) return null;
  return THEMES.find((t) => t.seasonal?.code.toLowerCase() === c)?.id ?? null;
}

/** Разбор списка открытых тем из sessionStorage; мусор отбрасывается. */
export function parseUnlocked(raw: string | null): ThemeId[] {
  try {
    const list: unknown = JSON.parse(raw ?? "[]");
    return Array.isArray(list) ? list.filter((id): id is ThemeId => !!findTheme(String(id))) : [];
  } catch {
    return [];
  }
}
