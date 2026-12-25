import dayjs from "dayjs";
import { monthGrid, normalizeRange, pickDay, presets } from "./dateRange";

describe("dateRange", () => {
  it("сетка месяца начинается с понедельника", () => {
    // 1 октября 2026 — четверг: перед ним 28, 29, 30 сентября.
    const grid = monthGrid(2026, 9);
    expect(grid).toHaveLength(42);
    expect(grid.slice(0, 4)).toEqual(["2026-09-28", "2026-09-29", "2026-09-30", "2026-10-01"]);
  });

  it("второй клик раньше первого — даты меняются местами", () => {
    const start = pickDay({ from: "", to: "" }, "2026-10-17");
    expect(start).toEqual({ from: "2026-10-17", to: "" });
    expect(pickDay(start, "2026-10-08")).toEqual({ from: "2026-10-08", to: "2026-10-17" });
    expect(pickDay(start, "2026-10-20")).toEqual({ from: "2026-10-17", to: "2026-10-20" });
    // Третий клик начинает новый период.
    expect(pickDay({ from: "2026-10-08", to: "2026-10-17" }, "2026-10-01")).toEqual({
      from: "2026-10-01",
      to: "",
    });
  });

  it("«по» раньше «с» из URL исправляется", () => {
    expect(normalizeRange({ from: "2026-10-17", to: "2026-10-08" })).toEqual({
      from: "2026-10-08",
      to: "2026-10-17",
    });
  });

  it("быстрые периоды", () => {
    const p = presets(dayjs("2026-10-21"));
    expect(p.find((x) => x.label === "7 дней")!.range).toEqual({ from: "2026-10-15", to: "2026-10-21" });
    expect(p.find((x) => x.label === "Этот месяц")!.range).toEqual({ from: "2026-10-01", to: "2026-10-21" });
  });
});
