import { describe, expect, it } from "vitest";
import { availableThemes, defaultTheme, parseUnlocked, resolveTheme, themeByCode } from "./themeRules";

const oct = new Date(2026, 9, 15);
const nov = new Date(2026, 10, 15);
const dec = new Date(2026, 11, 31);
const jan = new Date(2027, 0, 10);
const ids = (date: Date, unlocked: Parameters<typeof availableThemes>[1] = []) =>
  availableThemes(date, unlocked).map((t) => t.id);

describe("темы по сезону", () => {
  it("тема по умолчанию", () => {
    expect(defaultTheme(oct)).toBe("halloween");
    expect(defaultTheme(dec)).toBe("newyear");
    expect(defaultTheme(jan)).toBe("newyear");
    expect(defaultTheme(nov)).toBe("blueprint");
  });

  it("сезонная тема видна только в сезон или по коду", () => {
    expect(ids(nov)).toEqual(["blueprint", "light", "dark"]);
    expect(ids(oct)).toEqual(["blueprint", "light", "dark", "halloween"]);
    expect(ids(jan)).toEqual(["blueprint", "light", "dark", "newyear"]);
    expect(ids(nov, ["newyear"])).toEqual(["blueprint", "light", "dark", "newyear"]);
  });
});

describe("resolveTheme", () => {
  const r = (p: Partial<Parameters<typeof resolveTheme>[0]>) =>
    resolveTheme({ saved: null, sessionPick: null, date: nov, unlocked: [], ...p });

  it("без выбора — тема сезона", () => {
    expect(r({ date: oct })).toBe("halloween");
    expect(r({})).toBe("blueprint");
  });

  it("явный выбор важнее сезона", () => {
    expect(r({ saved: "light", date: oct })).toBe("light");
    expect(r({ saved: "halloween", date: oct })).toBe("halloween");
  });

  it("сохранённая сезонная тема вне сезона откатывается", () => {
    expect(r({ saved: "halloween" })).toBe("blueprint");
    expect(r({ saved: "unknown" })).toBe("blueprint");
  });

  it("тема по коду — только пока открыта в этой сессии", () => {
    expect(r({ saved: "dark", sessionPick: "newyear", unlocked: ["newyear"] })).toBe("newyear");
    // Сессия закончилась: кода нет — возвращается обычный выбор пользователя.
    expect(r({ saved: "dark", sessionPick: "newyear" })).toBe("dark");
  });
});

describe("коды", () => {
  it("без учёта регистра и пробелов", () => {
    expect(themeByCode("Halloween")).toBe("halloween");
    expect(themeByCode("  newyear ")).toBe("newyear");
    expect(themeByCode("NEWYEAR")).toBe("newyear");
    expect(themeByCode("dark")).toBeNull();
    expect(themeByCode("")).toBeNull();
  });

  it("список открытых тем из хранилища", () => {
    expect(parseUnlocked('["halloween","x"]')).toEqual(["halloween"]);
    expect(parseUnlocked("{oops")).toEqual([]);
    expect(parseUnlocked(null)).toEqual([]);
  });
});
