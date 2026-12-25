import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/errors";
import { handleGlobalError, setNavigate } from "./queryClient";

vi.mock("@mantine/notifications", () => ({ notifications: { show: vi.fn() } }));

describe("глобальная обработка ошибок", () => {
  it("401 → на /login", () => {
    const nav = vi.fn();
    setNavigate(nav);
    handleGlobalError(
      new ApiError(401, { code: "unauthorized", message: "", request_id: "r" }),
      new QueryClient(),
    );
    expect(nav).toHaveBeenCalledWith("/login");
  });

  it("403 → перезапросить me", () => {
    const qc = new QueryClient();
    const spy = vi.spyOn(qc, "invalidateQueries");
    handleGlobalError(new ApiError(403, { code: "forbidden", message: "", request_id: "r" }), qc);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["me"] });
  });
});
