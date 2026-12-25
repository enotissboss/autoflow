import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import { JqlPreview } from "./JqlPreview";

describe("предпросмотр запроса Jira", () => {
  it("показывает запрос; «Редактировать как JQL» переносит его в своё поле", () => {
    const onEdit = vi.fn();
    const settings = { mode: "builder", project: "PSD", statuses: ["Открыта"], created: "today" };
    renderWithProviders(<JqlPreview settings={settings} onEdit={onEdit} />);
    const jql = 'project = "PSD" AND status = "Открыта" AND created >= startOfDay() ORDER BY created DESC';
    expect(screen.getByText(jql)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Редактировать как JQL" }));
    expect(onEdit).toHaveBeenCalledWith({ ...settings, mode: "jql", jql });
  });

  it("без проекта — подсказка; неверная дата — текст ошибки вместо запроса", () => {
    renderWithProviders(
      <JqlPreview settings={{ created: "range", created_from: "вчера" }} onEdit={vi.fn()} />,
    );
    expect(screen.getByText(/ГГГГ-ММ-ДД/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Редактировать как JQL" })).not.toBeInTheDocument();
  });
});
