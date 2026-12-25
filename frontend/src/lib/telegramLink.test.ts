import { describe, expect, it } from "vitest";
import { telegramAppLink } from "./telegramLink";

describe("telegramAppLink", () => {
  it("t.me со start → tg://resolve", () => {
    expect(telegramAppLink("https://t.me/example_login_bot?start=login_ab-C_1")).toBe(
      "tg://resolve?domain=example_login_bot&start=login_ab-C_1",
    );
  });

  it("без start — только бот", () => {
    expect(telegramAppLink("https://t.me/example_login_bot")).toBe("tg://resolve?domain=example_login_bot");
  });

  it("не ссылка на бота — null", () => {
    expect(telegramAppLink("https://example.com/bot?start=x")).toBeNull();
    expect(telegramAppLink("не ссылка")).toBeNull();
    expect(telegramAppLink("https://t.me/joinchat/abc/def")).toBeNull();
  });
});
