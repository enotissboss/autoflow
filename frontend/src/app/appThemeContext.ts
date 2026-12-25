import { createContext, useContext } from "react";
import { DEFAULT_THEME, THEMES, themeOption, type AppThemeOption, type ThemeId } from "./theme";

export type AppThemeContextValue = {
  themeId: ThemeId;
  option: AppThemeOption;
  /** Темы, которые сейчас можно выбрать (обычные + сезонные в сезон или открытые кодом). */
  available: AppThemeOption[];
  /** Сезонная тема сейчас в своём сезоне (а не открыта кодом). */
  inSeason: (id: ThemeId) => boolean;
  setThemeId: (id: ThemeId) => void;
  /** Открывает сезонную тему по коду до конца сессии; null — неверный код. */
  unlock: (code: string) => ThemeId | null;
};

export const AppThemeContext = createContext<AppThemeContextValue>({
  themeId: DEFAULT_THEME,
  option: themeOption(DEFAULT_THEME),
  available: THEMES.filter((t) => !t.seasonal),
  inSeason: () => false,
  setThemeId: () => {},
  unlock: () => null,
});

/** Выбранная тема оформления и её смена (AppThemeProvider). */
export const useAppTheme = () => useContext(AppThemeContext);
