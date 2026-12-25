import { describe, expect, it } from "vitest";
import type { BlockDefinition } from "../../api/types";
import { credentialFields, missingCredentials } from "./credentialFields";
import { botUsername, GUIDES, humanCheckResult, parseServiceAccountKey } from "./guides";

describe("результат проверки подключения", () => {
  it("бот — по @username", () => {
    expect(humanCheckResult("telegram_bot", true, "Подключено: @shop_bot").title).toBe(
      "Бот @shop_bot найден",
    );
    expect(botUsername("Подключено: @shop_bot")).toBe("@shop_bot");
  });

  it("Google — email сервисного аккаунта", () => {
    expect(
      humanCheckResult("google_service_account", true, "Подключено: a@p.iam.gserviceaccount.com"),
    ).toMatchObject({
      ok: true,
      email: "a@p.iam.gserviceaccount.com",
    });
  });

  it("OpenRouter — остаток лимита", () => {
    expect(humanCheckResult("openrouter", true, "Подключено: осталось $7.65 из лимита ключа")).toEqual({
      ok: true,
      title: "Ключ OpenRouter работает",
      detail: "Баланс: осталось $7.65 из лимита ключа",
    });
  });

  it("ошибка — текст сервера как есть", () => {
    expect(humanCheckResult("telegram_bot", false, "Telegram не принял токен")).toEqual({
      ok: false,
      title: "Подключение не работает",
      detail: "Telegram не принял токен",
    });
  });
});

describe("файл ключа Google", () => {
  it("достаёт email сервисного аккаунта", () => {
    const key = {
      type: "service_account",
      client_email: "bot@proj.iam.gserviceaccount.com",
      private_key: "-----",
    };
    expect(parseServiceAccountKey(JSON.stringify(key))).toEqual({
      email: "bot@proj.iam.gserviceaccount.com",
    });
  });

  it.each([
    ["не JSON", "привет"],
    ["не сервисный аккаунт", JSON.stringify({ type: "authorized_user" })],
    ["без ключа", JSON.stringify({ type: "service_account", client_email: "x@y" })],
  ])("отклоняет: %s", (_, text) => {
    expect(parseServiceAccountKey(text)).toHaveProperty("error");
  });
});

describe("мастера", () => {
  it("у каждого шага есть заголовок, ссылки — https", () => {
    for (const g of Object.values(GUIDES)) {
      expect(g.steps.length).toBeGreaterThan(0);
      for (const s of g.steps) {
        expect(s.title).not.toBe("");
        if (s.link) expect(s.link.href).toMatch(/^https:\/\//);
      }
    }
    expect(GUIDES.telegram_bot.steps[0].link?.href).toBe("https://t.me/BotFather");
    expect(GUIDES.openrouter.steps.some((s) => s.link?.href === "https://openrouter.ai/settings/keys")).toBe(
      true,
    );
  });
});

describe("подключения блока", () => {
  const ai = {
    type: "ai.ask",
    version: 1,
    category: "transform",
    title: "Запрос к ИИ",
    description: "",
    credential_type: "openrouter",
    ports: [],
    settings_schema: {
      type: "object",
      required: ["credential_id"],
      properties: {
        credential_id: { type: "string", "x-widget": "credential" },
        bot_credential_id: { type: "string", "x-widget": "credential", "x-credential-type": "telegram_bot" },
      },
    },
    output_schema: {},
  } as BlockDefinition;

  it("тип поля — x-credential-type или тип блока", () => {
    expect(credentialFields(ai)).toEqual([
      { field: "credential_id", type: "openrouter", required: true },
      { field: "bot_credential_id", type: "telegram_bot", required: false },
    ]);
  });

  it("не выбрано — только обязательные", () => {
    expect(missingCredentials(ai, {})).toEqual([{ field: "credential_id", type: "openrouter" }]);
    expect(missingCredentials(ai, { credential_id: "c1" })).toEqual([]);
  });
});
