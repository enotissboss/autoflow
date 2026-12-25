import { Badge } from "@mantine/core";
import type { AutomationStatus, ExecutionStatus, StepStatus, UserStatus } from "../api/types";

type Kind = AutomationStatus | ExecutionStatus | StepStatus | UserStatus;

const MAP: Record<Kind, { label: string; color: string }> = {
  active: { label: "Включена", color: "green" },
  inactive: { label: "Выключена", color: "gray" },
  queued: { label: "В очереди", color: "blue" },
  running: { label: "Выполняется", color: "blue" },
  waiting: { label: "Ждёт", color: "orange" },
  success: { label: "Успешно", color: "green" },
  failed: { label: "Ошибка", color: "red" },
  skipped: { label: "Пропущен", color: "gray" },
  pending: { label: "Заявка", color: "yellow" },
  blocked: { label: "Заблокирован", color: "red" },
};

export function StatusBadge({ status, label }: { status: Kind; label?: string }) {
  const m = MAP[status] ?? { label: status, color: "gray" };
  return (
    <Badge color={m.color} variant="light">
      {label ?? m.label}
    </Badge>
  );
}
