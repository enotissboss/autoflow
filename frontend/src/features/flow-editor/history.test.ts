import { History } from "./history";

describe("History", () => {
  it("отменяет и повторяет шаги по порядку", () => {
    const h = new History("a");
    h.commit("b");
    h.commit("c");
    expect(h.undo()).toBe("b");
    expect(h.undo()).toBe("a");
    expect(h.undo()).toBeNull();
    expect(h.present).toBe("a");
    expect(h.redo()).toBe("b");
    expect(h.redo()).toBe("c");
    expect(h.redo()).toBeNull();
  });

  it("новая правка после отмены стирает ветку «Повторить»", () => {
    const h = new History(1);
    h.commit(2);
    h.commit(3);
    h.undo();
    h.commit(4);
    expect(h.canRedo).toBe(false);
    expect(h.undo()).toBe(2);
    expect(h.undo()).toBe(1);
  });

  it("хранит не больше limit шагов", () => {
    const h = new History(0, 3);
    for (let i = 1; i <= 10; i++) h.commit(i);
    expect(h.undo()).toBe(9);
    expect(h.undo()).toBe(8);
    expect(h.undo()).toBe(7);
    expect(h.canUndo).toBe(false);
  });
});
