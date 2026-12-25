// Единственное место, где читается import.meta.env. Здесь только публичные значения.
export const config = {
  appTitle: import.meta.env.VITE_APP_TITLE || "AutoFlow",
  isDev: import.meta.env.DEV,
};
