import type { ExecutionStep } from "../../api/types";
import type { RunStatus } from "../flow-editor/EditorContext";

/** Статусы узлов по шагам запуска. Узлы без шага подсвечиваются как «не дошли». */
export function runStatusFromSteps(steps: ExecutionStep[]): Map<string, RunStatus> {
  const m = new Map<string, RunStatus>();
  for (const s of steps) m.set(s.node_id, s.status);
  return m;
}
