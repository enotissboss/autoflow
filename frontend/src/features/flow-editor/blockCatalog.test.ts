import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { blockOf, buildCatalog, latestBlocks } from "./blockCatalog";

const def = (type: string, version: number) =>
  ({ type, version, title: `${type} v${version}` }) as BlockDefinition;

describe("каталог блоков по версиям", () => {
  const list = [def("schedule.daily", 2), def("schedule.daily", 1), def("telegram.send_message", 1)];

  it("узел получает свою версию, без версии — последнюю", () => {
    const catalog = buildCatalog(list);
    expect(blockOf(catalog, "schedule.daily", 1)?.title).toBe("schedule.daily v1");
    expect(blockOf(catalog, "schedule.daily")?.title).toBe("schedule.daily v2");
    expect(blockOf(catalog, "schedule.daily", 3)).toBeUndefined();
  });

  it("палитра — только последние версии", () => {
    expect(latestBlocks(list).map((b) => b.title)).toEqual(["schedule.daily v2", "telegram.send_message v1"]);
  });
});
