import { describe, expect, it } from "vitest";
import { chatFromPayload, parseChatId, uniqueChats } from "./chatIds";

describe("ввод ID чата", () => {
  it("принимает число, в том числе группы с -100", () => {
    expect(parseChatId(" -1004345356318 ", [])).toEqual({ id: -1004345356318 });
    expect(parseChatId("123456789", [])).toEqual({ id: 123456789 });
  });

  it("понятные ошибки", () => {
    expect(parseChatId("@my_channel", [])).toMatchObject({ error: expect.stringContaining("Похоже на имя") });
    expect(parseChatId("ivan_petrov", [])).toMatchObject({ error: expect.stringContaining("Похоже на имя") });
    expect(parseChatId("https://t.me/x", [])).toMatchObject({
      error: expect.stringContaining("Похоже на имя"),
    });
    expect(parseChatId("", [])).toMatchObject({ error: expect.stringContaining("Введите ID") });
    expect(parseChatId("12a", [])).toMatchObject({ error: expect.stringContaining("Нужно число") });
    expect(parseChatId("0", [])).toHaveProperty("error");
    expect(parseChatId("5", [5])).toEqual({ error: "Этот чат уже в списке" });
  });
});

describe("чаты из прошлых запусков", () => {
  it("берёт message.chat с названием, без повторов", () => {
    const group = { message: { chat: { id: -100123, type: "supergroup", title: "Продажи" } } };
    const user = { message: { chat: { id: 42, type: "private", first_name: "Иван" } } };
    expect(uniqueChats([group, user, group, {}, null])).toEqual([
      { id: -100123, title: "Продажи" },
      { id: 42, title: "Иван" },
    ]);
    expect(chatFromPayload({ chat: { id: 7, type: "private" } })).toEqual({ id: 7, title: "личный чат" });
  });
});
