import { describe, expect, it } from "vitest";
import { buildOf } from "../api/build";
import { CURRENT, fixesLabel, RELEASES, releaseAnchor, releaseDate, totals } from "./changelog";

const parts = (v: string) => v.split(".").map(Number);
const newer = (a: string, b: string) => {
  const [x, y] = [parts(a), parts(b)];
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] > y[i];
  return false;
};

describe("история версий", () => {
  it("сверху новая, номера растут, до 1.0", () => {
    expect(CURRENT).toBe(RELEASES[0]);
    for (let i = 1; i < RELEASES.length; i++) {
      expect(newer(RELEASES[i - 1].version, RELEASES[i].version)).toBe(true);
      expect(RELEASES[i - 1].date >= RELEASES[i].date).toBe(true);
    }
    expect(parts(CURRENT.version)[0]).toBe(0);
  });

  it("у каждой версии название, суть и главное", () => {
    for (const r of RELEASES) {
      expect(r.version).toMatch(/^\d+\.\d+\.\d+$/);
      expect(r.name.length).toBeGreaterThan(2);
      expect(r.summary).not.toBe("");
      expect(r.highlights.length).toBeGreaterThan(0);
      expect(r.changes.length + r.fixes.length).toBeGreaterThan(0);
    }
  });

  it("подписи и якоря", () => {
    expect(releaseAnchor("0.10.0")).toBe("v0-10-0");
    expect(releaseDate("2026-10-25")).toBe("25 октября 2026");
    expect(fixesLabel(1)).toBe("1 исправление");
    expect(fixesLabel(3)).toBe("3 исправления");
    expect(fixesLabel(9)).toBe("9 исправлений");
    expect(fixesLabel(11)).toBe("11 исправлений");
    expect(totals().fixes).toBe(RELEASES.reduce((n, r) => n + r.fixes.length, 0));
  });
});

describe("новая сборка на сервере", () => {
  it("узнаёт сборку по главному скрипту", () => {
    expect(buildOf('<script type="module" src="/assets/main-iiErZvjs.js"></script>')).toBe("/assets/main-iiErZvjs.js");
    expect(buildOf('<script type="module" src="/src/main.tsx"></script>')).toBeNull();
  });
});
