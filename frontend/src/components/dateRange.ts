import dayjs from "dayjs";

/** Дата в формате YYYY-MM-DD (как в URL фильтров). Пустая строка — не задана. */
export type Ymd = string;
export type Range = { from: Ymd; to: Ymd };

export const MONTHS = [
  "Январь",
  "Февраль",
  "Март",
  "Апрель",
  "Май",
  "Июнь",
  "Июль",
  "Август",
  "Сентябрь",
  "Октябрь",
  "Ноябрь",
  "Декабрь",
];
export const WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

export const ymd = (d: dayjs.Dayjs) => d.format("YYYY-MM-DD");
export const formatRu = (v: Ymd) => (v ? dayjs(v).format("DD.MM.YYYY") : "");

/** 42 дня сетки месяца (6 недель), неделя с понедельника. */
export function monthGrid(year: number, month: number): Ymd[] {
  const first = dayjs(new Date(year, month, 1));
  const shift = (first.day() + 6) % 7; // 0 — понедельник
  const start = first.subtract(shift, "day");
  return Array.from({ length: 42 }, (_, i) => ymd(start.add(i, "day")));
}

/**
 * Клик по дню при выборе периода: первый клик — начало, второй — конец.
 * Конец раньше начала не бывает: даты меняются местами.
 */
export function pickDay(range: Range, day: Ymd): Range {
  if (!range.from || range.to) return { from: day, to: "" };
  return day < range.from ? { from: day, to: range.from } : { from: range.from, to: day };
}

/** Период из URL: если «по» раньше «с», меняем местами. */
export function normalizeRange(range: Range): Range {
  return range.from && range.to && range.to < range.from ? { from: range.to, to: range.from } : range;
}

export function presets(today = dayjs()): { label: string; range: Range }[] {
  const t = ymd(today);
  return [
    { label: "Сегодня", range: { from: t, to: t } },
    { label: "Вчера", range: { from: ymd(today.subtract(1, "day")), to: ymd(today.subtract(1, "day")) } },
    { label: "7 дней", range: { from: ymd(today.subtract(6, "day")), to: t } },
    { label: "30 дней", range: { from: ymd(today.subtract(29, "day")), to: t } },
    { label: "Этот месяц", range: { from: ymd(today.startOf("month")), to: t } },
  ];
}
