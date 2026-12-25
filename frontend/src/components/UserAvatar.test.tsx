import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders } from "../test/render";
import { UserAvatar } from "./UserAvatar";

const user = {
  id: "u1",
  telegram_id: 123,
  username: "ivan",
  name: "Иван Петров",
  role: "user",
  status: "active",
} as const;

describe("UserAvatar", () => {
  it("показывает фото с сервера", () => {
    renderWithProviders(<UserAvatar user={user} size={28} />);
    expect(screen.getByRole("img", { name: "Иван Петров" })).toHaveAttribute(
      "src",
      "/api/v1/auth/me/avatar?u=123",
    );
  });

  it("нет фото (404) — инициалы", () => {
    renderWithProviders(<UserAvatar user={user} size={28} />);
    fireEvent.error(screen.getByRole("img", { name: "Иван Петров" }));
    expect(screen.getByText("ИП")).toBeInTheDocument();
  });
});
