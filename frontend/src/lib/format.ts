import dayjs from "dayjs";

export function formatDateTime(iso: string | null | undefined) {
  if (!iso) return "—";
  return dayjs(iso).format("DD.MM.YYYY HH:mm");
}

export function formatDuration(ms: number | null | undefined) {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} мс`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(s < 10 ? 1 : 0)} с`;
  const m = Math.floor(s / 60);
  return `${m} мин ${Math.round(s % 60)} с`;
}

/** Номер страницы (с 1) → offset. */
export const pageToOffset = (page: number, limit: number) => (page - 1) * limit;
export const totalPages = (total: number, limit: number) => Math.max(1, Math.ceil(total / limit));

/** Доллары: мелкие суммы — с 4 знаками, чтобы не превращались в $0.00. */
export function formatUsd(value: number | null | undefined) {
  if (value === null || value === undefined) return "—";
  const abs = Math.abs(value);
  const digits = abs > 0 && abs < 0.01 ? 4 : 2;
  return `$${value.toFixed(digits)}`;
}

/** «только что», «5 мин назад», «3 ч назад», «вчера 18:20», иначе дата. */
export function formatRelative(iso: string | null | undefined, now: Date = new Date()) {
  if (!iso) return "—";
  const t = dayjs(iso);
  const min = Math.floor((now.getTime() - t.valueOf()) / 60_000);
  if (min < 1) return "только что";
  if (min < 60) return `${min} мин назад`;
  if (min < 24 * 60 && t.isSame(now, "day")) return `${Math.floor(min / 60)} ч назад`;
  if (t.isSame(dayjs(now).subtract(1, "day"), "day")) return `вчера ${t.format("HH:mm")}`;
  return t.format(t.isSame(now, "year") ? "DD.MM" : "DD.MM.YYYY");
}
