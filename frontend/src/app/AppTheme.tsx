import { MantineProvider } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { readSession, readStorage, writeSession, writeStorage } from "../lib/storage";
import { AppThemeContext } from "./appThemeContext";
import { buildTheme, themeOption, type ThemeId } from "./theme";
import { availableThemes, inSeason, parseUnlocked, resolveTheme, themeByCode } from "./themeRules";

const STORAGE_KEY = "af.theme";
/** Сезонная тема, выбранная вне сезона по коду, — только до конца сессии. */
const SESSION_PICK_KEY = "af.theme.session";
const UNLOCKED_KEY = "af.theme.unlocked";

/**
 * Выбранная тема оформления: Mantine-тема + атрибут data-af-theme на <html>
 * (по нему styles.css меняет сетку, украшения и цвета холста).
 * Обычный выбор хранится в браузере; сезонные темы — по дате или по коду на одну сессию.
 */
export function AppThemeProvider({ children }: { children: ReactNode }) {
  const [now] = useState(() => new Date());
  const [saved, setSaved] = useState(() => readStorage(STORAGE_KEY));
  const [sessionPick, setSessionPick] = useState(() => readSession(SESSION_PICK_KEY));
  const [unlocked, setUnlocked] = useState(() => parseUnlocked(readSession(UNLOCKED_KEY)));
  const themeId = resolveTheme({ saved, sessionPick, date: now, unlocked });
  const option = themeOption(themeId);
  const mobile = !!useMediaQuery("(max-width: 48em)");
  const mantineTheme = useMemo(() => buildTheme(themeId, mobile), [themeId, mobile]);

  useEffect(() => {
    document.documentElement.dataset.afTheme = themeId;
  }, [themeId]);

  const value = useMemo(
    () => ({
      themeId,
      option,
      available: availableThemes(now, unlocked),
      inSeason: (id: ThemeId) => inSeason(themeOption(id), now),
      setThemeId: (id: ThemeId) => {
        const picked = themeOption(id);
        if (picked.seasonal && !inSeason(picked, now)) {
          // Открыта кодом: обычный выбор в браузере не трогаем, после сессии он вернётся.
          writeSession(SESSION_PICK_KEY, id);
          setSessionPick(id);
        } else {
          writeStorage(STORAGE_KEY, id);
          writeSession(SESSION_PICK_KEY, null);
          setSaved(id);
          setSessionPick(null);
        }
      },
      unlock: (code: string) => {
        const id = themeByCode(code);
        if (id && !unlocked.includes(id)) {
          const next = [...unlocked, id];
          writeSession(UNLOCKED_KEY, JSON.stringify(next));
          setUnlocked(next);
        }
        return id;
      },
    }),
    [themeId, option, now, unlocked],
  );

  return (
    <AppThemeContext.Provider value={value}>
      <MantineProvider theme={mantineTheme} forceColorScheme={option.scheme}>
        {children}
      </MantineProvider>
    </AppThemeContext.Provider>
  );
}
