import { createTheme, type MantineColorsTuple, type MantineThemeOverride } from "@mantine/core";
import type { IconName } from "../components/Icon";

// Фирменная палитра AutoFlow («Чертёж»): мятный акцент на тёмно-зелёном фоне.
const mint: MantineColorsTuple = [
  "#e6fbf2",
  "#d2f4e6",
  "#a8e9cd",
  "#7fe0b8",
  "#5bd6a3",
  "#44cf96",
  "#36cb8f",
  "#27b37b",
  "#1b9f6c",
  "#008a5b",
];

// Тёмная шкала Mantine с зелёным оттенком: фон, панели, рамки.
const blueprintDark: MantineColorsTuple = [
  "#e9efe9",
  "#b9c9c1",
  "#8aa69a",
  "#5d7f71",
  "#3e7a68",
  "#2f5d50",
  "#1a4a3f",
  "#163f36",
  "#123c33",
  "#0d2e27",
];

// Нейтральный графит (стандартная тёмная шкала Mantine).
const graphite: MantineColorsTuple = [
  "#c9c9c9",
  "#b8b8b8",
  "#828282",
  "#696969",
  "#424242",
  "#3b3b3b",
  "#2e2e2e",
  "#242424",
  "#1f1f1f",
  "#141414",
];

// Новогодняя ночь: тёмно-синий фон, красный акцент.
const winterNight: MantineColorsTuple = [
  "#e8eef8",
  "#bccadf",
  "#8ea3c4",
  "#61799f",
  "#435d86",
  "#334a70",
  "#24385a",
  "#1b2c49",
  "#16243d",
  "#0f1a2d",
];
const holly: MantineColorsTuple = [
  "#fff5f5",
  "#ffe3e3",
  "#ffc9c9",
  "#ffa8a8",
  "#ff8787",
  "#ff6b6b",
  "#fa5252",
  "#f03e3e",
  "#e03131",
  "#c92a2a",
];

// Хеллоуин: фиолетовая ночь, тыквенный акцент.
const witchNight: MantineColorsTuple = [
  "#efe9f5",
  "#cbbfd9",
  "#a593bd",
  "#7f6a9c",
  "#5f4a7e",
  "#4a3866",
  "#382a51",
  "#2b2042",
  "#221935",
  "#171126",
];
const pumpkin: MantineColorsTuple = [
  "#fff4e6",
  "#ffe8cc",
  "#ffd8a8",
  "#ffc078",
  "#ffa94d",
  "#ff922b",
  "#fd7e14",
  "#f76707",
  "#e8590c",
  "#d9480f",
];

export type ThemeId = "blueprint" | "light" | "dark" | "newyear" | "halloween";

export type NavItem = "automations" | "executions" | "credentials" | "users" | "settings";
export type NavIcons = Record<NavItem, IconName>;

export type AppThemeOption = {
  id: ThemeId;
  title: string;
  description: string;
  /** Украшение у логотипа (монохромный значок). */
  decor?: IconName;
  /** Цвета для превью в настройках: фон, панель, акцент. */
  swatches: [string, string, string];
  /** Значки пунктов меню слева. */
  navIcons: NavIcons;
  /** Светлая или тёмная схема Mantine. */
  scheme: "light" | "dark";
  /**
   * Сезонная тема: по умолчанию у всех в свои месяцы (1–12),
   * в остальное время открывается кодом до конца сессии.
   */
  seasonal?: { months: number[]; code: string };
  overrides: MantineThemeOverride;
};

const standardIcons: NavIcons = {
  automations: "flow",
  executions: "play",
  credentials: "plug",
  users: "users",
  settings: "sliders",
};

const base = {
  autoContrast: true,
  defaultRadius: "md",
  fontFamily: "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
} satisfies MantineThemeOverride;

export const THEMES: AppThemeOption[] = [
  {
    id: "blueprint",
    title: "Стилистическая",
    description: "Фирменная тема AutoFlow: мятный акцент на тёмно-зелёном",
    swatches: [blueprintDark[7], blueprintDark[6], mint[3]],
    navIcons: standardIcons,
    scheme: "dark",
    overrides: {
      primaryColor: "mint",
      primaryShade: { light: 8, dark: 3 },
      colors: { mint, dark: blueprintDark },
    },
  },
  {
    id: "light",
    title: "Белая",
    description: "Светлый фон и тот же мятный акцент",
    swatches: ["#eef3f0", "#ffffff", mint[8]],
    navIcons: standardIcons,
    scheme: "light",
    overrides: {
      primaryColor: "mint",
      primaryShade: { light: 8, dark: 3 },
      colors: { mint },
    },
  },
  {
    id: "dark",
    title: "Тёмная",
    description: "Спокойный графит без цветного оттенка",
    swatches: [graphite[7], graphite[6], "#748ffc"],
    navIcons: standardIcons,
    scheme: "dark",
    overrides: {
      primaryColor: "indigo",
      primaryShade: { light: 7, dark: 4 },
      colors: { mint, dark: graphite },
    },
  },
  {
    id: "newyear",
    title: "Новогодняя",
    description: "Зимняя ночь, снег и гирлянда",
    decor: "tree",
    scheme: "dark",
    seasonal: { months: [12, 1], code: "NewYear" },
    swatches: [winterNight[7], winterNight[6], holly[6]],
    navIcons: {
      automations: "tree",
      executions: "gift",
      credentials: "bell",
      users: "snowman",
      settings: "snowflake",
    },
    overrides: {
      primaryColor: "holly",
      primaryShade: { light: 8, dark: 6 },
      colors: { mint, holly, dark: winterNight },
    },
  },
  {
    id: "halloween",
    title: "Хеллоуинская",
    description: "Фиолетовая ночь и тыквенный акцент",
    decor: "pumpkin",
    scheme: "dark",
    seasonal: { months: [10], code: "Halloween" },
    swatches: [witchNight[7], witchNight[6], pumpkin[6]],
    navIcons: {
      automations: "pumpkin",
      executions: "bat",
      credentials: "web",
      users: "ghost",
      settings: "orb",
    },
    overrides: {
      primaryColor: "pumpkin",
      primaryShade: { light: 8, dark: 6 },
      colors: { mint, pumpkin, dark: witchNight },
    },
  },
];

export const DEFAULT_THEME: ThemeId = "blueprint";

export const findTheme = (id: string | null | undefined) => THEMES.find((t) => t.id === id);
export const themeOption = (id: ThemeId) => findTheme(id) ?? THEMES[0];

/** Тема Mantine; на телефоне окна (Modal) открываются во весь экран. */
export const buildTheme = (id: ThemeId, mobile = false) =>
  createTheme({
    ...base,
    ...themeOption(id).overrides,
    components: { Modal: { defaultProps: { fullScreen: mobile } } },
  });

/** Тема по умолчанию («Чертёж») — для тестов и мест без выбора темы. */
export const theme = buildTheme(DEFAULT_THEME);
