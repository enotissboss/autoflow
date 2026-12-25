import { isConfirmSkipped, SKIP_CONFIRM_MS, skipConfirmFor } from "./skipConfirm";

describe("skipConfirm", () => {
  beforeEach(() => window.localStorage.clear());

  it("по умолчанию подтверждение спрашивается", () => {
    expect(isConfirmSkipped("delete-block")).toBe(false);
  });

  it("после галочки не спрашивает 30 минут, потом снова спрашивает", () => {
    const now = 1_000_000;
    skipConfirmFor("delete-block", SKIP_CONFIRM_MS, now);
    expect(isConfirmSkipped("delete-block", now + 1)).toBe(true);
    expect(isConfirmSkipped("delete-block", now + SKIP_CONFIRM_MS - 1)).toBe(true);
    expect(isConfirmSkipped("delete-block", now + SKIP_CONFIRM_MS)).toBe(false);
    // Просроченная отметка удаляется.
    expect(window.localStorage.getItem("af.skipConfirm.delete-block")).toBeNull();
  });

  it("отметка одного действия не влияет на другие", () => {
    skipConfirmFor("delete-block");
    expect(isConfirmSkipped("delete-automation")).toBe(false);
  });

  it("мусор в хранилище считается «спрашивать»", () => {
    window.localStorage.setItem("af.skipConfirm.delete-block", "abc");
    expect(isConfirmSkipped("delete-block")).toBe(false);
  });

  it("без localStorage просто спрашивает каждый раз", () => {
    const spy = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    expect(isConfirmSkipped("delete-block")).toBe(false);
    spy.mockRestore();
  });
});
