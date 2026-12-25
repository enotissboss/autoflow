import { afterEach, describe, expect, it, vi } from "vitest";
import { copyText } from "./clipboard";

const secure = (value: boolean) =>
  Object.defineProperty(window, "isSecureContext", { value, configurable: true });

describe("copyText", () => {
  afterEach(() => vi.restoreAllMocks());

  it("на http (без Clipboard API) копирует через скрытое поле", async () => {
    secure(false);
    let copied = "";
    document.execCommand = vi.fn(() => {
      copied = (document.activeElement as HTMLTextAreaElement | null)?.value ?? "";
      return true;
    });
    expect(await copyText("http://example.com/t/abc")).toBe(true);
    expect(copied).toBe("http://example.com/t/abc");
    expect(document.querySelector("textarea")).toBeNull();
  });

  it("не получилось — false (кнопка подскажет скопировать вручную)", async () => {
    secure(false);
    document.execCommand = vi.fn(() => false);
    expect(await copyText("x")).toBe(false);
  });

  it("на https — через Clipboard API", async () => {
    secure(true);
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    expect(await copyText("y")).toBe(true);
    expect(writeText).toHaveBeenCalledWith("y");
  });
});
