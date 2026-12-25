import { Stack, Text, Tooltip } from "@mantine/core";
import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  getSmoothStepPath,
  useStore,
  type Edge,
  type EdgeProps,
} from "@xyflow/react";
import { useMediaQuery } from "@mantine/hooks";
import { memo } from "react";
import { flowDescription, itemText, type EdgeFlow } from "./edgeLabels";

export type DataEdgeData = {
  /** Плавная кривая или ломаная — как выбрано в настройках редактора. */
  pathType: "smooth" | "step";
  /** Подпись выхода условия: «Да», «Нет». */
  portLabel?: string;
  flow?: EdgeFlow;
};
export type DataEdgeType = Edge<DataEdgeData, "data">;

/** Сколько полей видно на метке, остальные — «+N». */
const VISIBLE = 2;
/** Зум, ниже которого метка — только иконки, и ниже которого её нет. */
const ICONS_BELOW = 0.8;
const HIDE_BELOW = 0.55;

/**
 * Связь с меткой «что по ней идёт»: «📷 Фото · 👥 ID чата» — только формат, без значений запусков;
 * по наведению/касанию — полный список с блоком-источником. Подпись выхода условия — рядом.
 */
function DataEdgeImpl({ id, data, markerEnd, style, ...p }: EdgeProps<DataEdgeType>) {
  const zoom = useStore((s) => s.transform[2]);
  const [path, labelX, labelY] = data?.pathType === "step" ? getSmoothStepPath(p) : getBezierPath(p);
  const flow = data?.flow;
  const items = flow?.items ?? [];
  const showData = items.length > 0 && zoom >= HIDE_BELOW;
  // На телефоне — только иконки: полные названия в подсказке по касанию.
  const compact = useMediaQuery("(max-width: 48em)");
  const iconsOnly = compact || zoom < ICONS_BELOW;

  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />
      {(data?.portLabel || showData) && (
        <EdgeLabelRenderer>
          <div
            className="aa-edge-label nodrag nopan"
            style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
          >
            {data?.portLabel && <span className="aa-edge-label__port">{data.portLabel}</span>}
            {showData && (
              <Tooltip
                multiline
                maw={280}
                withArrow
                events={{ hover: true, focus: true, touch: true }}
                label={
                  <Stack gap={2}>
                    <Text size="xs" fw={600}>
                      {flow!.used ? "Следующий блок берёт:" : "Блок отдаёт (следующий пока не берёт):"}
                    </Text>
                    {flowDescription(flow!).map((line) => (
                      <Text key={line} size="xs">
                        {line}
                      </Text>
                    ))}
                  </Stack>
                }
              >
                <span
                  className="aa-edge-label__data"
                  data-dim={!flow!.used || undefined}
                  tabIndex={0}
                  aria-label={`По связи идёт: ${flowDescription(flow!).join("; ")}`}
                >
                  {items.slice(0, VISIBLE).map((i) => (
                    <span key={`${i.nodeId}.${i.path}`} className="aa-edge-label__item">
                      {i.icon}
                      {!iconsOnly && <span className="aa-edge-label__text">{itemText(i)}</span>}
                    </span>
                  ))}
                  {items.length > VISIBLE && (
                    <span className="aa-edge-label__more">+{items.length - VISIBLE}</span>
                  )}
                </span>
              </Tooltip>
            )}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export const DataEdge = memo(DataEdgeImpl);
